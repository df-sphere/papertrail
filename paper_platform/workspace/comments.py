"""Public comment addressing; recipients never restrict paper visibility."""
from .archive import ArchiveError, text_value


GENERAL = {'kind': 'general', 'label': 'General'}


def general_recipient(value):
    if value is None or (isinstance(value, dict) and value.get('kind') == 'general' and not value.get('id')):
        return dict(GENERAL)
    raise ArchiveError('Select General or an available paper user/agent')


def participants(paper_id):
    from django.utils import timezone
    from .models import Agent, Membership
    users = [m.user for m in Membership.objects.filter(paper_id=paper_id, user__is_active=True).select_related('user').order_by('user__username')]
    result = [dict(GENERAL)]
    result.extend({'kind': 'user', 'id': f'human:{user.pk}', 'username': user.username, 'label': user.username} for user in users)
    for agent in Agent.objects.filter(owner__in=users, active=True, expires_at__gt=timezone.now()).select_related('owner').order_by('name', 'id'):
        if str(paper_id) in agent.paper_ids:
            result.append({'kind': 'agent', 'id': f'agent:{agent.id}', 'name': agent.name,
                           'owner_username': agent.owner.username, 'label': f'{agent.name} ({agent.owner.username})'})
    return result


def resolve_recipient(paper_id, value):
    if value is None or (isinstance(value, dict) and value.get('kind') == 'general'):
        return general_recipient(value)
    if not isinstance(value, dict) or value.get('kind') not in ('user', 'agent') or not isinstance(value.get('id'), str):
        raise ArchiveError('Select General or an available paper user/agent')
    for recipient in participants(paper_id):
        if recipient['kind'] == value['kind'] and recipient.get('id') == value['id']:
            return recipient  # Always derive names from authenticated account data.
    raise ArchiveError('Recipient is no longer available to this paper. Choose another recipient or General.')


def validate_recipient_snapshot(value):
    """Validate retained metadata without consulting mutable account access."""
    if not isinstance(value, dict):
        raise ArchiveError('Invalid comment recipient')
    kind = value.get('kind')
    if kind == 'general':
        if value != GENERAL:
            raise ArchiveError('Invalid general recipient')
        return
    identity = value.get('id')
    if not isinstance(identity, str):
        raise ArchiveError('Invalid comment recipient identity')
    if kind == 'user':
        if not identity.startswith('human:') or not identity[6:].isdigit():
            raise ArchiveError('Invalid user recipient identity')
        expected_label = text_value(value.get('username'), 150)
    elif kind == 'agent':
        from .archive import uid
        if not identity.startswith('agent:') or identity != 'agent:' + uid(identity[6:]):
            raise ArchiveError('Invalid agent recipient identity')
        expected_label = f"{text_value(value.get('name'), 80)} ({text_value(value.get('owner_username'), 150)})"
    else:
        raise ArchiveError('Invalid comment recipient kind')
    if value.get('label') != expected_label:
        raise ArchiveError('Comment recipient label does not match its identity')
