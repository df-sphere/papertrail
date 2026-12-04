"""Human-only account email verification. Codes are never returned through the API."""
import hashlib
import hmac
import secrets
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .archive import ArchiveError
from .models import AccountEmail, EmailDelivery
from .email_notifications import configuration
from .views import human_only


def status(user):
    row = AccountEmail.objects.filter(user=user).first()
    config = configuration()
    value = {'address': row.address if row else '', 'verified': bool(row and row.verified_at),
             'configured': config['configured'], 'delivery_status': '', 'delivery_error': ''}
    if user.username == 'root' and user.is_superuser:
        value['missing_configuration'] = config['missing']
    if row:
        last = EmailDelivery.objects.filter(user=user, email_version=row.version).order_by('-created_at').first()
        if last:
            value.update(delivery_status=last.status, delivery_error=last.error)
        value['can_resend_at'] = (row.requested_at + timedelta(seconds=60)).isoformat() if row.requested_at else None
    return value


def request_code(row):
    now = timezone.now()
    if row.requested_at and now - row.requested_at < timedelta(seconds=60):
        raise ArchiveError('Please wait 60 seconds before requesting another verification code.')
    if EmailDelivery.objects.filter(user=row.user, category='verify', created_at__gte=now - timedelta(hours=1)).count() >= 5:
        raise ArchiveError('Verification limit reached. Please try again in an hour.')
    row.version = uuid4()
    code = f'{secrets.randbelow(1000000):06d}'
    row.code_hash = hashlib.sha256((str(row.version) + ':' + code).encode()).hexdigest()
    row.expires_at, row.requested_at, row.failed_attempts = now + timedelta(minutes=30), now, 0
    row.save()
    from django.conf import settings
    body = 'Your Papertrail verification code is ' + code + '. It expires in 30 minutes. Enter it in Account & agents → Email.'
    EmailDelivery.objects.create(user=row.user, email_version=row.version, recipient=row.address,
        category='verify', event_key='verify:' + str(row.version), payload={
            'from': settings.PAPER_EMAIL_FROM, 'to': [row.address], 'subject': 'Verify your Papertrail email',
            'text': body, 'html': '<p>Your Papertrail verification code:</p><p><strong>' + code +
            '</strong></p><p>Expires in 30 minutes. Enter it in Account &amp; agents → Email.</p>'})


@api_view(['GET', 'PATCH', 'DELETE'])
def email_account(request):
    human_only(request)  # Even delegated agents cannot redirect human notifications.
    if request.method == 'GET':
        return Response(status(request.user), headers={'Cache-Control': 'no-store'})
    with transaction.atomic():
        # Serialize address changes and verification requests for this user.
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        row, _ = AccountEmail.objects.get_or_create(user=request.user)
        if request.method == 'DELETE':
            row.address, row.verified_at, row.code_hash = '', None, ''
            row.version = uuid4()
            row.save()
            get_user_model().objects.filter(pk=request.user.pk).update(email='')
        else:
            value = request.data.get('email')
            if not isinstance(value, str) or len(value) > 254:
                raise ArchiveError('Enter a valid email address.')
            value = value.strip()
            try:
                validate_email(value)
            except ValidationError:
                raise ArchiveError('Enter a valid email address.')
            if value != row.address:
                row.address, row.verified_at, row.code_hash = value, None, ''
                row.version = uuid4()
                row.save()
                get_user_model().objects.filter(pk=request.user.pk).update(email='')
            if not row.verified_at and configuration()['configured']:
                request_code(row)
    return Response(status(request.user), headers={'Cache-Control': 'no-store'})


@api_view(['POST'])
def resend_code(request):
    human_only(request)
    if not configuration()['configured']:
        raise ArchiveError('Email delivery is not configured. Ask the administrator to configure Resend.')
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        row = AccountEmail.objects.filter(user=request.user).first()
        if not row or not row.address or row.verified_at:
            raise ArchiveError('Save an unverified email address first.')
        request_code(row)
    return Response(status(request.user), headers={'Cache-Control': 'no-store'})


@api_view(['POST'])
def verify_code(request):
    human_only(request)
    error = ''
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        row = AccountEmail.objects.filter(user=request.user).first()
        code = request.data.get('code')
        if (not row or not row.code_hash or not row.expires_at or row.expires_at <= timezone.now()
                or row.failed_attempts >= 5):
            error = 'Verification expired or unavailable. Request a new code.'
        elif not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
            error = 'Enter the six-digit verification code.'
        elif not hmac.compare_digest(row.code_hash, hashlib.sha256((str(row.version) + ':' + code).encode()).hexdigest()):
            row.failed_attempts += 1
            row.save(update_fields=['failed_attempts'])
            error = 'Incorrect verification code.'
        else:
            row.verified_at, row.code_hash = timezone.now(), ''
            row.save(update_fields=['verified_at', 'code_hash'])
            get_user_model().objects.filter(pk=request.user.pk).update(email=row.address)
    if error:
        raise ArchiveError(error)
    return Response(status(request.user), headers={'Cache-Control': 'no-store'})
