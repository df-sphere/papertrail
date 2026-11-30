"""Branch merges share staging reviews; only publication advances the destination."""
import copy
from django.contrib.auth import get_user_model
from rest_framework.exceptions import PermissionDenied
from .archive import ArchiveError, Conflict, ancestors, branch_name
from .branch_policy import branch_creator, can_edit_branch, owner_id
from .models import Agent, Membership
from .agent_permissions import level, require


def allowed(actor, capability):
    return actor.get('kind') == 'human' or getattr(actor, 'permission_levels', {}).get(capability, 'disabled') != 'disabled'


def can_edit(records, row, actor):
    return (getattr(actor, 'content_editor', True) and allowed(actor, 'content') and
            (can_edit_branch(records, row.branch, actor) or owner_id(actor) == owner_id(row.actor)))


def can_publish(records, row, actor):
    return getattr(actor, 'content_editor', True) and can_edit_branch(records, row.branch, actor)


def can_choose(records, row, actor, item):
    if item.get('root_required'):
        from .branch_policy import can_write_master
        return (getattr(actor, 'content_editor', True) and can_write_master(actor)
                and allowed(actor, 'conflicts') and allowed(actor, 'deletions'))
    return can_edit(records, row, actor) and allowed(actor, 'conflicts')


def source(archive, row, records):
    return archive.head(row.merge_source_branch, records)


def stale(archive, row, records):
    return bool(row.merge_source_branch and source(archive, row, records)['id'] != row.merge_source_commit)


def prepare(archive, records, actor, request, body, target):
    require(request, 'branches', staging=True)
    branch_name(target['branch'])
    name = branch_name(body['merge_source_branch'])
    if name == target['branch']:
        raise ArchiveError('Choose different source and destination branches.')
    incoming = archive.head(name, records)
    if body.get('expected_source') != incoming['id']:
        raise Conflict('The source branch changed. Refresh before starting the merge.')
    if incoming['id'] in ancestors(records, target['id']):
        raise ArchiveError('The source is already included in the destination history.')
    if target['branch'] in getattr(actor, 'unclaimed_branches', ()):
        raise ArchiveError('Create a locally owned destination branch before merging into imported history.')
    users = get_user_model().objects.filter(is_active=True)
    if target['branch'] == 'master':
        owner = users.filter(username='root', is_superuser=True).first()
    else:
        creator = branch_creator(records, target['branch'])
        identity = owner_id(creator or {})
        owner = users.filter(pk=identity).first() if identity and identity.isdecimal() else None
    if not owner or not Membership.objects.filter(user=owner, paper_id=archive.paper_id, role__in=('owner', 'editor')).exists():
        raise ArchiveError('The destination needs an active local owner with paper editing access.')
    from .merging import common_base
    base = common_base(records, target['id'], incoming['id'])
    state = copy.deepcopy(incoming['state'])
    state['threads'] = {}
    return dict(owner=owner, base_commit=base['id'], state=state,
                merge_source_branch=name, merge_source_commit=incoming['id'])


def refresh(archive, records, row, target):
    from .merging import common_base
    incoming = source(archive, row, records)
    if incoming['id'] in ancestors(records, target['id']):
        raise Conflict('The source has already been merged. Close this redundant proposal.')
    row.base_commit = common_base(records, target['id'], incoming['id'])['id']
    row.merge_source_commit = incoming['id']
    row.state = copy.deepcopy(incoming['state'])
    row.state['threads'] = {}


def validate_decisions(request, actor, row, conflicts):
    """Root deletion decisions are explicit even when only one branch removed data."""
    protected = [item for item in conflicts if item.get('root_required')]
    if not protected:
        return
    for item in protected:
        decision = item.get('resolution') or {}
        if not decision.get('root_authorized'):
            raise PermissionDenied('Root must review each removal or restoration decision before merging.')
        author = decision.get('actor', {})
        if author.get('kind') == 'agent':
            from .agent_permissions import active_chain, effective
            agent = Agent.objects.filter(pk=author['id'].removeprefix('agent:'), owner__username='root', owner__is_superuser=True, owner__is_active=True).first()
            if (not agent or not active_chain(agent) or str(row.paper_id) not in agent.paper_ids
                    or effective(agent)['deletions'] == 'disabled'):
                raise PermissionDenied('A deletion reviewer no longer has authority. Root must review that decision again.')
            if effective(agent)['deletions'] == 'approval' and not (
                    actor.get('kind') == 'human' and request.user.username == 'root' and request.user.is_superuser):
                raise PermissionDenied('This agent\'s deletion decision requires root approval. Root must save that choice before the destination owner publishes.')
    # Recheck a root agent publishing deletions, including grants revoked after
    # it saved its choices. Other owners may incorporate root-reviewed changes.
    if isinstance(request.auth, Agent) and request.user.username == 'root':
        if level(request, 'deletions') != 'allowed':
            raise PermissionDenied('Root must approve publication or grant current deletion authority.')
        require(request, 'deletions')
