"""Branch ownership and safe, append-only publication after discussion updates."""
from .archive import ArchiveError, Conflict, parents_of


class BranchPermissionDenied(ArchiveError):
    status = 403


def branch_creator(records, branch):
    # The first event ON this branch creates it. Its inherited parent may belong
    # to somebody else, and subsequent comments never transfer ownership.
    return next((record['actor'] for record in records if record['branch'] == branch), None)


def is_discussion_change(command):
    return command.get('type') in ('comment', 'resolve') or (
        command.get('type') == 'delete' and command.get('kind') == 'comment')


def can_edit_branch(records, branch, actor):
    if branch == 'master':
        return actor.get('kind') == 'human' and bool(actor.get('deletion_admin'))
    if branch.startswith('review/'):
        return False
    if branch in getattr(actor, 'unclaimed_branches', ()):
        return False
    creator = branch_creator(records, branch)
    return bool(creator and creator['id'] == actor['id'])


def require_working_creator(records, branch, actor):
    # Master and managed review operations retain their existing entry-point
    # rules. This guard also runs under the archive lock at the append boundary.
    if branch == 'master' or branch.startswith('review/'):
        return
    if branch in getattr(actor, 'unclaimed_branches', ()):
        raise BranchPermissionDenied('This branch was imported from another installation. Create your own branch to edit; comments are still allowed.')
    creator = branch_creator(records, branch)
    if creator and creator['id'] != actor['id']:
        raise BranchPermissionDenied('Only this branch\'s creator can change its content. You can comment or create your own branch.')


def content_state(state):
    return {key: value for key, value in state.items() if key != 'threads'}


def require_compatible_head(records, head, expected):
    """Permit only intervening discussion updates; never rewrite or merge content.

    Walk the actual first-parent history so a content edit followed by a revert
    cannot silently bypass the stale-content check. All snapshots remain intact.
    """
    if head['id'] == expected:
        return
    by_id = {record['id']: record for record in records}
    base = by_id.get(expected) if isinstance(expected, str) else None
    if not base:
        raise Conflict('The paper changed. Refresh and review your draft before retrying.')
    original = content_state(base['state'])
    current = head
    while current['id'] != expected:
        parents = parents_of(current)
        if (len(parents) != 1 or current.get('operation') not in ('comment', 'resolve', 'delete')
                or content_state(current['state']) != original):
            raise Conflict('The paper changed. Content changed while you were editing; review the latest revision before retrying.')
        current = by_id[parents[0]]
