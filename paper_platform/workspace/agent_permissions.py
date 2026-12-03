"""Database-backed delegation. Content publication requires an explicit grant."""
from rest_framework.exceptions import PermissionDenied
from .archive import ArchiveError
from .models import Agent

CAPABILITIES = {
    'content': ('Edit papers, experiments and sections', 'allowed'),
    'publish': ('Commit paper and experiment changes without human approval', 'approval'),
    'comments': ('Comment and resolve discussions', 'allowed'),
    'reminders': ('Manage personal paper reminders', 'allowed'),
    'branches': ('Create branches and prepare merges', 'allowed'),
    'runs': ('Record experiment runs and results', 'allowed'),
    'papers': ('Add and remove papers', 'disabled'),
    'collaborators': ('Manage paper collaborators', 'disabled'),
    'repositories': ('Manage repository connections and SSH identities', 'disabled'),
    'users': ('Create and remove human accounts', 'disabled'),
    'agents': ('Manage delegated agents and credentials', 'disabled'),
    'account': ('Manage account details and preferences', 'disabled'),
    'deletions': ('Remove experiments and comments', 'disabled'),
    'merges': ('Complete branch merges', 'disabled'),
    'conflicts': ('Resolve merge conflicts and competing edits', 'disabled'),
}
LEVELS = ('disabled', 'approval', 'allowed')


def effective(agent):
    result = {key: agent.permissions.get(key, default) for key, (_, default) in CAPABILITIES.items()}
    current, visited = agent, {agent.pk}
    while current.parent_id:
        current = current.parent
        if current.pk in visited or len(visited) > 16:
            return {key: 'disabled' for key in CAPABILITIES}
        visited.add(current.pk)
        for key, (_, default) in CAPABILITIES.items():
            result[key] = min((result[key], current.permissions.get(key, default)), key=LEVELS.index)
    return result


def active_chain(agent):
    from django.utils import timezone
    current, visited, scope = agent, set(), set(agent.paper_ids)
    while current:
        if current.pk in visited or len(visited) > 16 or not current.active or (current.expires_at and current.expires_at <= timezone.now()):
            return False
        visited.add(current.pk)
        scope &= set(current.paper_ids)
        current = current.parent
    agent.paper_ids = sorted(scope)
    return True


def can_commit_without_review(agent):
    permissions = effective(agent)
    return permissions['publish'] == 'allowed' and permissions['content'] == 'allowed'


def clean_permissions(value):
    if not isinstance(value, dict) or set(value) - set(CAPABILITIES):
        raise ArchiveError('Choose only documented agent capabilities.')
    if any(level not in LEVELS for level in value.values()):
        raise ArchiveError('Choose Disabled, Requires approval or Allowed for each capability.')
    return dict(value)


def level(request, capability):
    return effective(request.auth)[capability] if isinstance(request.auth, Agent) else 'allowed'


def require(request, capability, *, staging=False):
    value = level(request, capability)
    if value == 'disabled':
        raise PermissionDenied('This agent is not allowed to ' + CAPABILITIES[capability][0].lower() + '.')
    if value == 'approval' and not staging and request.method not in ('GET', 'HEAD', 'OPTIONS'):
        if capability in ('content', 'publish'):
            raise PermissionDenied('This action requires human approval. Prepare a staging proposal for review.')
        if not getattr(request, '_approved_action', None):
            from .approvals import request_approval
            request_approval(request, capability)
    if isinstance(request.auth, Agent):
        request._delegated_capabilities = getattr(request, '_delegated_capabilities', set()) | {capability}
    return value
