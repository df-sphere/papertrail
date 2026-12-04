"""Database outbox and Resend transport. Website mutations never perform network I/O."""
import html
import json
import logging
from datetime import timedelta
from email.utils import parseaddr
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q, F
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import AccountEmail, EmailDelivery, Membership, RoomMember, UserPreferences
from .preferences import read_preferences
from .recipients import recipient_identities

logger = logging.getLogger(__name__)
CATEGORY_PREF = {'comment': 'emailComments', 'chat': 'emailChatMentions',
                 'task': 'emailTasks', 'general': 'emailGeneralComments'}


def configuration(values=None):
    values = values or {key: getattr(settings, key) for key in
                        ('RESEND_API_KEY', 'PAPER_EMAIL_FROM', 'PAPER_PUBLIC_URL')}
    missing = []
    if not values.get('RESEND_API_KEY'):
        missing.append('RESEND_API_KEY')
    sender = values.get('PAPER_EMAIL_FROM', '')
    try:
        validate_email(parseaddr(sender)[1])
        valid_sender = bool(sender and '\n' not in sender and '\r' not in sender)
    except (ValidationError, ValueError):
        valid_sender = False
    if not valid_sender:
        missing.append('PAPER_EMAIL_FROM')
    try:
        url = urlsplit(values.get('PAPER_PUBLIC_URL', ''))
    except ValueError:
        url = urlsplit('')
    if (not url.hostname or url.username or url.password or url.query or url.fragment or
            (url.scheme != 'https' and not (settings.DEBUG and url.scheme == 'http' and
             url.hostname in ('127.0.0.1', 'localhost', '::1')))):
        missing.append('PAPER_PUBLIC_URL')
    return {'configured': not missing, 'missing': missing}


def enabled(account, category):
    values = read_preferences(account.user)
    return bool(account.address and account.verified_at and account.user.is_active and
                values['emailNotifications'] and values[CATEGORY_PREF[category]])


def self_authored(user, actor):
    # An owned agent is a separate author: its requests may need human attention.
    return actor.get('kind') in ('human', 'user') and actor.get('id') == f'human:{user.pk}'


def queue(account, paper_id, category, key, reference):
    if not enabled(account, category) or self_authored(account.user, reference.get('actor', {})):
        return
    if not Membership.objects.filter(user=account.user, paper_id=paper_id).exists():
        return
    EmailDelivery.objects.get_or_create(user=account.user, event_key=key, defaults={
        'email_version': account.version, 'recipient': account.address, 'paper_id': paper_id,
        'category': category, 'reference': reference})


def enqueue_comment(paper_id, thread, comment):
    recipient = comment.get('recipient', {'kind': 'general'})
    general = recipient.get('kind') == 'general'
    for account in AccountEmail.objects.filter(verified_at__isnull=False, user__is_active=True,
            user_id__in=Membership.objects.filter(paper_id=paper_id).values('user_id')).select_related('user'):
        if general or recipient.get('id') in recipient_identities(account.user):
            queue(account, paper_id, 'general' if general else 'comment', 'comment:' + comment['id'], {
                'thread_id': thread['id'], 'comment_id': comment['id'], 'actor': comment['actor']})


def enqueue_chat(message, tags):
    for account in AccountEmail.objects.filter(verified_at__isnull=False, user__is_active=True,
            user_id__in=RoomMember.objects.filter(room=message.room).values('user_id')).select_related('user'):
        if {tag['id'] for tag in tags} & recipient_identities(account.user):
            queue(account, message.room.paper_id, 'chat', 'chat:' + str(message.pk), {
                'message_id': str(message.pk), 'room_id': str(message.room_id), 'actor': message.actor})


def pending_items(user, paper_id):
    from .pending import inbox_data
    request = SimpleNamespace(user=user, auth=None, query_params={}, method='GET')
    return inbox_data(request, str(paper_id), paginate=False)['items']


def discover_tasks():
    """Reconcile persisted Pending actions; repeated scans cannot duplicate emails."""
    for account in AccountEmail.objects.filter(verified_at__isnull=False, user__is_active=True,
            user__userpreferences__email_notifications=True).select_related('user'):
        if not enabled(account, 'task'):
            continue
        since = UserPreferences.objects.get(user=account.user).email_enabled_at
        since = max(since or account.verified_at, account.verified_at)
        for paper_id in Membership.objects.filter(user=account.user).values_list('paper_id', flat=True):
            try:
                items = pending_items(account.user, paper_id)
                for item in items:
                    if item['kind'] == 'comment' or item.get('status') in ('done', 'closed'):
                        continue
                    # Pending already excludes content drafts before submission.
                    # Merge drafts may need human conflict resolution before they
                    # can become ready, so notify their responsible user too.
                    if item['kind'] == 'room_access' and not item.get('can_decide'):
                        continue
                    created = parse_datetime(item['created_at'])
                    if not created or created < since:
                        continue
                    queue(account, paper_id, 'task', 'task:' + item['id'], {
                        'item_id': item['id'], 'actor': item.get('actor', {})})
            except Exception:
                # One inaccessible/removed paper must not stop delivery for others.
                logger.exception('Could not reconcile email tasks for paper %s', paper_id)


def target_for(row):
    """Recheck membership, room privacy and unresolved status just before delivery."""
    for item in pending_items(row.user, row.paper_id):
        ref = row.reference
        if ((ref.get('item_id') and ref['item_id'] == item['id']) or
                (ref.get('thread_id') and ref['thread_id'] == item.get('thread_id')) or
                (ref.get('message_id') and ref['message_id'] == item.get('message_id'))):
            return item
    return None


def eligible(row):
    account = AccountEmail.objects.filter(user=row.user, version=row.email_version,
        address=row.recipient, user__is_active=True).select_related('user').first()
    if not account:
        return False
    if row.category == 'verify':
        return bool(not account.verified_at and account.expires_at and account.expires_at > timezone.now()
                    and account.code_hash and account.failed_attempts < 5)
    if not enabled(account, row.category):
        return False
    try:
        return target_for(row) is not None
    except Exception as error:
        from rest_framework.exceptions import NotFound, PermissionDenied
        if isinstance(error, (NotFound, PermissionDenied)):
            return False
        raise


def message_payload(row):
    item = target_for(row)
    if not item:
        return None
    actor = row.reference.get('actor', {})
    name = actor.get('username') or actor.get('label') or 'A collaborator'
    labels = {'comment': 'A comment needs your attention', 'general': 'A new General comment',
              'chat': 'You were mentioned in Chat', 'task': 'An action needs your attention'}
    title = labels[row.category]
    focus = row.reference.get('thread_id') or row.reference.get('message_id') or item['id']
    # Keep email content brief. The authenticated site holds private comments/files.
    link = settings.PAPER_PUBLIC_URL + '/?' + urlencode({'pending': str(row.paper_id), 'focus': focus})
    if item.get('review_url') and item['kind'] in ('draft', 'merge', 'approval'):
        link = settings.PAPER_PUBLIC_URL + item['review_url']
    text = f'{title} in Papertrail.\n\nFrom: {name}\nOpen: {link}\n\nManage email notifications in Account & agents → Preferences.'
    return {'from': settings.PAPER_EMAIL_FROM, 'to': [row.recipient], 'subject': 'Papertrail · ' + title,
            'text': text, 'html': '<p>' + html.escape(title) + ' in Papertrail.</p><p>From: ' +
            html.escape(name) + '</p><p><a href="' + html.escape(link, quote=True) +
            '">Open in Papertrail</a></p><p>Manage email notifications in Account &amp; agents → Preferences.</p>'}


class DeliveryError(Exception):
    def __init__(self, message, retryable=False, delay=60):
        super().__init__(message)
        self.retryable, self.delay = retryable, delay


def send_resend(payload, key):
    request = Request('https://api.resend.com/emails', data=json.dumps(payload).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + settings.RESEND_API_KEY, 'Content-Type': 'application/json',
                 'Idempotency-Key': key, 'User-Agent': 'Papertrail/0.26'})
    try:
        with urlopen(request, timeout=15) as response:
            value = json.loads(response.read(65536))
        if not isinstance(value, dict) or not isinstance(value.get('id'), str):
            raise DeliveryError('Resend returned an incomplete response.', True)
        return value['id'][:100]
    except HTTPError as error:
        try:
            delay = max(1, min(3600, int(error.headers.get('Retry-After', '60'))))
        except (TypeError, ValueError):
            delay = 60
        retryable = error.code in (408, 409, 425, 429) or error.code >= 500
        if error.code in (401, 403):
            message = 'Resend rejected the sender configuration. Ask the administrator to check the key and domain.'
        else:
            message = f'Resend returned HTTP {error.code}.'
        raise DeliveryError(message, retryable, delay) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise DeliveryError('Could not confirm delivery to Resend. Retrying safely.', True) from None


def deliver_one(identity):
    if not configuration()['configured']:
        return False
    now, lease = timezone.now(), uuid4()
    available = EmailDelivery.objects.filter(pk=identity, next_attempt_at__lte=now).filter(
        Q(status='pending') | Q(status='sending', leased_until__lt=now))
    if not available.update(status='sending', lease=lease, leased_until=now + timedelta(minutes=2)):
        return False
    row = EmailDelivery.objects.select_related('user').get(pk=identity)
    owned = EmailDelivery.objects.filter(pk=identity, lease=lease, status='sending')
    try:
        if not eligible(row):
            owned.update(status='cancelled', payload={}, error='', lease=None, leased_until=None)
            return False
        # Resend retains idempotency keys for 24h. Never blindly retry an uncertain
        # request outside that window, including after a long service outage.
        if row.first_attempt_at and now - row.first_attempt_at >= timedelta(hours=23):
            owned.update(status='uncertain', payload={}, error='Delivery could not be confirmed within the safe retry window.',
                         lease=None, leased_until=None)
            return False
        payload = row.payload or message_payload(row)
        if not payload:
            owned.update(status='cancelled', payload={}, lease=None, leased_until=None)
            return False
        first = row.first_attempt_at or now
        owned.update(payload=payload, first_attempt_at=first, attempts=F('attempts') + 1)
        provider_id = send_resend(payload, 'papertrail/' + str(row.pk))
        owned.update(status='sent', sent_at=timezone.now(), provider_id=provider_id, payload={},
                     error='', lease=None, leased_until=None)
    except DeliveryError as error:
        delay = max(error.delay, min(3600, 30 * 2 ** min(row.attempts, 7)))
        owned.update(status='pending' if error.retryable else 'failed', error=str(error),
                     next_attempt_at=timezone.now() + timedelta(seconds=delay), lease=None, leased_until=None)
    except Exception:
        logger.exception('Email outbox processing failed for %s', identity)
        owned.update(status='pending', error='Delivery worker encountered an error; will retry.',
                     next_attempt_at=timezone.now() + timedelta(minutes=1), lease=None, leased_until=None)
    return True


def due_ids(limit=20):
    now = timezone.now()
    return list(EmailDelivery.objects.filter(next_attempt_at__lte=now).filter(
        Q(status='pending') | Q(status='sending', leased_until__lt=now)).order_by('created_at').values_list('pk', flat=True)[:limit])
