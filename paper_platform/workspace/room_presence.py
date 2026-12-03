"""Private room rosters and expiring presence, never proof of model availability."""
from datetime import timedelta
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view
from .archive import ArchiveError
from .community import fields, response
from .models import Agent, AgentService, AgentInboxRequest, RoomAgent, RoomMember, UserPresence
from .agent_permissions import active_chain
from .views import human_only


def has_room_access(room, user, agent=None):
    if not RoomMember.objects.filter(room=room, user=user).exists():
        return False
    return not isinstance(agent, Agent) or RoomAgent.objects.filter(room=room, agent=agent).exists()


def display_actor(actor):
    value = dict(actor)
    username = value.get('username') or value.get('owner_username')
    if username:
        value['label'] = f'{value.get("name", "Agent")} ({username})' if value.get('kind') == 'agent' else username
    return value


def human_status(user):
    row = UserPresence.objects.filter(user=user).first()
    now = timezone.now()
    status = 'offline'
    if row and row.last_seen > now-timedelta(seconds=65):
        status = 'online' if row.last_active > now-timedelta(minutes=3) else 'away'
    return {'status': status, 'last_seen': row.last_seen if row else None}


def agent_status(agent):
    from .chat import live, service_data
    services = list(AgentService.objects.filter(agent=agent).order_by('-last_seen'))
    current = [s for s in services if live(s)]
    status = 'offline'
    if active_chain(agent) and current:
        states = [service_data(s)['status'] for s in current]
        status = next((s for s in ('working', 'ready', 'paused', 'needs_attention') if s in states), 'offline')
        if status == 'ready':
            status = 'listening' if agent.auto_reply_rooms or agent.auto_reply_comments else 'auto_reply_off'
    elif active_chain(agent) and agent.last_seen:
        status = 'recently_active' if agent.last_seen > timezone.now()-timedelta(minutes=2) else 'offline'
    if active_chain(agent) and AgentInboxRequest.objects.filter(agent=agent,status='working',lease_until__gt=timezone.now()).exists():
        status='working'
    return {'status': status, 'last_seen': agent.last_seen,
            'auto_reply_rooms': agent.auto_reply_rooms, 'auto_reply_comments': agent.auto_reply_comments}


@api_view(['POST'])
def presence(request):
    human_only(request)
    fields(request.data, ('active',))
    active = request.data.get('active', False)
    if type(active) is not bool:
        raise ArchiveError('active must be true or false.')
    now = timezone.now()
    row, created = UserPresence.objects.get_or_create(user=request.user,
        defaults={'last_seen': now, 'last_active': now if active else now-timedelta(minutes=4)})
    if not created:
        changes = {'last_seen': now}
        if active: changes['last_active'] = now
        UserPresence.objects.filter(pk=row.pk).update(**changes)
    return response({'ok': True})
