import hashlib
import secrets
from datetime import timedelta
from django.utils import timezone
from django.db.models import Q
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from .models import Agent, StagingCredential, ChatJob


class AgentAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return 'Bearer'

    def authenticate(self, request):
        header = request.headers.get('Authorization', '')
        if not header:
            return None
        if not header.startswith('Bearer '):
            raise AuthenticationFailed('Expected Bearer credentials')
        digest = hashlib.sha256(header[7:].encode()).hexdigest()
        agent = Agent.objects.select_related('owner').filter(
            unexpired_tokens(), token_hash=digest, active=True, owner__is_active=True).first()
        if not agent:
            job = ChatJob.objects.select_related('conversation__service__agent__owner').filter(
                token_hash=digest, status__in=('running', 'waiting_approval', 'waiting_input'),
                lease_until__gt=timezone.now(), conversation__service__agent__active=True,
                conversation__service__agent__owner__is_active=True).first()
            if job:
                agent = job.conversation.service.agent
                request.chat_job = job
        if not agent:
            credential = StagingCredential.objects.select_related('agent__owner', 'proposal').filter(
                token_hash=digest, expires_at__gt=timezone.now(), agent__active=True,
                agent__owner__is_active=True).first()
            if credential and (credential.agent.expires_at is None or credential.agent.expires_at > timezone.now()):
                agent = credential.agent
                request.staging_credential = credential
        from .agent_permissions import active_chain
        if not agent or not active_chain(agent):
            raise AuthenticationFailed('Invalid, expired or revoked agent credential')
        now = timezone.now()
        if not agent.last_seen or agent.last_seen < now - timedelta(seconds=15):
            Agent.objects.filter(pk=agent.pk).update(last_seen=now)
            agent.last_seen = now
        return agent.owner, agent


def unexpired_tokens():
    return Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())


def issue_agent(owner, name, papers, *, never_expires=False):
    token = secrets.token_urlsafe(36)
    agent = Agent.objects.create(owner=owner, name=name, paper_ids=papers, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                 expires_at=None if never_expires else timezone.now() + timedelta(days=30))
    return agent, token


class AttributedActor(dict):
    """Serializable author snapshot with request-local authorization context."""
    def __init__(self, values, unclaimed_branches=(), master_writer=False, content_editor=True):
        super().__init__(values)
        self.unclaimed_branches = frozenset(unclaimed_branches)
        self.master_writer = master_writer
        self.content_editor = content_editor


def attribution(request):
    user = request.user
    owner = user.get_full_name() or user.username
    owner = owner.replace('\n', ' ').replace('\r', ' ')
    if isinstance(request.auth, Agent):
        agent = request.auth
        values = {'id': f'agent:{agent.id}', 'kind': 'agent', 'label': f'{agent.name} ({owner})', 'name': agent.name, 'owner_username': user.username, 'owner_id': str(user.pk), 'owner_name': owner, 'deletion_admin': False}
    else:
        values = {'id': f'human:{user.pk}', 'kind': 'human', 'label': owner, 'username': user.username, 'owner_username': user.username, 'owner_id': str(user.pk), 'owner_name': owner, 'deletion_admin': user.username == 'root' and user.is_superuser}
    result = AttributedActor(values, getattr(request, '_unclaimed_branches', ()),
                           master_writer=user.username == 'root' and user.is_superuser,
                           content_editor=getattr(request, '_paper_editor', True))
    result.delegated_capabilities = getattr(request, '_delegated_capabilities', set())
    if isinstance(request.auth, Agent):
        from .agent_permissions import effective
        result.permission_levels = effective(request.auth)
    return result


def delegated(actor, capability):
    return capability in getattr(actor, 'delegated_capabilities', ())


def root_authorized(actor, capability='deletions'):
    return (actor.get('kind') == 'human' and actor.get('deletion_admin')) or (
        getattr(actor, 'master_writer', False) and delegated(actor, capability))
