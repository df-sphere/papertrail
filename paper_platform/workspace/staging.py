"""Durable unpublished proposals and atomic, revision-checked content publication."""
import copy
import difflib
import json
from urllib.parse import urlencode

from django.db import transaction
from rest_framework.exceptions import PermissionDenied, NotFound

from .archive import ArchiveError, Conflict, apply_change, canonical, fingerprint, immutable_write, text_value, uid
from .branch_policy import can_edit_branch, owner_id
from .conflicts import assembled, normalized, plan
from .models import Agent, StagingComment, StagingProposal, StagingRevision
from .agent_permissions import level, require

OPEN = ('draft', 'ready', 'changes_requested')
SNAPSHOT_FIELDS = ('title', 'base_commit', 'target_commit', 'merge_source_branch', 'merge_source_commit', 'merge_paper', 'state', 'runs', 'resolutions', 'review_required', 'status', 'result_commit')
PAPER_REPAIR = 'paper-repair:'


def review_url(proposal):
    return '/?' + urlencode({'paper': str(proposal.paper_id), 'staging': str(proposal.pk)})


def request_hash(actor, body):
    return fingerprint(canonical({'actor': actor['id'], 'body': body}))


def snapshot(proposal):
    return {key: copy.deepcopy(getattr(proposal, key)) for key in SNAPSHOT_FIELDS}


def remember(proposal, actor, action, key, digest):
    StagingRevision.objects.create(proposal=proposal, revision=proposal.revision, actor=dict(actor),
        action=action, snapshot=snapshot(proposal), request_id=key, request_hash=digest)


def get_proposal(archive, identity, *, include_deleted=False):
    row = StagingProposal.objects.filter(pk=uid(str(identity)), paper_id=archive.paper_id).first()
    if not row:
        raise ArchiveError('Staging proposal does not exist in this paper.')
    if row.status == 'deleted' and not include_deleted:
        raise NotFound('This saved draft has been deleted.')
    return row


def can_edit(archive, records, proposal, actor):
    if proposal.merge_source_branch:
        from .merge_tasks import can_edit as can_edit_merge
        return can_edit_merge(records, proposal, actor)
    return (getattr(actor, 'content_editor', True) and owner_id(actor) == str(proposal.owner_id)
            and can_edit_branch(records, proposal.branch, actor))


def create(archive, request, actor, body, key):
    require(request, 'content', staging=True)
    key = uid(key)
    digest = request_hash(actor, body)
    with archive.lock():
        records = archive.records()
        branch = body.get('branch', 'master')
        head = archive.head(branch, records)
        if not body.get('merge_source_branch') and not can_edit_branch(records, branch, actor):
            raise PermissionDenied('Create a proposal on a branch you or your agents own.')
        old = StagingProposal.objects.filter(paper_id=archive.paper_id, request_id=key).first()
        if old:
            if old.request_hash != digest:
                raise Conflict('Request identifier reused for a different proposal.')
            if old.status == 'deleted':
                raise Conflict('That draft was deleted. Start a new draft with a new request identifier.')
            return old
        if body.get('expected_head') != head['id']:
            raise Conflict('The branch changed. Refresh before starting this proposal.')
        review = body.get('review_first', True)
        if type(review) is not bool:
            raise ArchiveError('review_first must be true or false.')
        review = review or level(request, 'publish') != 'allowed' or level(request, 'content') == 'approval'
        state = copy.deepcopy(head['state'])
        state['threads'] = {}
        values = dict(owner=request.user, base_commit=head['id'], state=state)
        if body.get('merge_source_branch'):
            from .merge_tasks import prepare
            values = prepare(archive, records, actor, request, body, head)
            review = review or any(level(request, cap) == 'approval' for cap in ('merges', 'branches', 'conflicts'))
        with transaction.atomic():
            row = StagingProposal.objects.create(paper_id=archive.paper_id, branch=branch,
                actor=dict(actor), title=text_value(body.get('title'), 240),
                target_commit=head['id'], review_required=review,
                request_id=key, request_hash=digest, **values)
            remember(row, actor, 'create', key, digest)
        return row


def branch_comparison(proposal, records):
    by_id = {r['id']: r for r in records}
    return plan(by_id[proposal.base_commit]['state'], by_id[proposal.target_commit]['state'],
                proposal.state, proposal.resolutions, review_deletions=bool(proposal.merge_source_branch))


def paper_state(state):
    """Unwrap normalized PDFs before another three-way comparison."""
    manuscript = copy.deepcopy(state.get('manuscript'))
    if manuscript and 'retained_pdf' in manuscript:
        manuscript = manuscript['retained_pdf']
    return {'title': state['title'], 'manuscript': manuscript}


def comparison(archive, proposal, records):
    state, conflicts = branch_comparison(proposal, records)
    if proposal.merge_source_branch and proposal.merge_paper:
        repair = proposal.merge_paper
        decisions = {key[len(PAPER_REPAIR):]: value for key, value in proposal.resolutions.items()
                     if key.startswith(PAPER_REPAIR)}
        corrected, changes = plan(repair['base'], paper_state(state),
            {'title': repair['document']['title'], 'manuscript': {'source': repair['document']}}, decisions)
        for item in changes:
            item['id'] = PAPER_REPAIR + item['id']
            item['path'] = ['Merged-paper corrections'] + item['path']
            item['paper_repair'] = True
        state.update(title=corrected['title'], manuscript=corrected.get('manuscript'))
        conflicts += changes
    return state, conflicts


def diff(before, after):
    # Compiled PDF metadata and historical discussions are not draft edits.
    from .conflicts import normalized
    before, after = normalized(before), normalized(after)
    result = []
    for path, old, new in (
        ('workspace.json', json.dumps(before, indent=2, sort_keys=True, ensure_ascii=False),
         json.dumps(after, indent=2, sort_keys=True, ensure_ascii=False)),
        ('manuscript.' + ('tex' if ((after.get('manuscript') or {}).get('source') or {}).get('format') == 'latex' else 'md'), ((before.get('manuscript') or {}).get('source') or {}).get('body', ''),
         ((after.get('manuscript') or {}).get('source') or {}).get('body', '')),
    ):
        if old == new:
            continue
        chunks, length = [], 0
        for chunk in difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                          fromfile='a/' + path, tofile='b/' + path):
            chunks.append(chunk)
            length += len(chunk)
            if length > 256 * 1024:
                break
        result.append({'path': path, 'patch': ''.join(chunks)[:256 * 1024], 'truncated': length > 256 * 1024})
    return result


def workspace_changes(before, after):
    """Describe the proposed result relative to its pinned destination snapshot."""
    from .conflicts import normalized
    before, after = normalized(before), normalized(after)
    result = {'paper': any(before.get(key) != after.get(key)
                          for key in ('title', 'description', 'manuscript'))}
    for collection, flag in (('experiments', 'deleted'), ('tabs', 'removed')):
        changes = {}
        old, new = before.get(collection, {}), after.get(collection, {})
        for key in sorted(old.keys() | new.keys()):
            previous, current = old.get(key), new.get(key)
            if previous == current:
                continue
            if current is None or current.get(flag):
                kind = 'removed'
            elif previous is None:
                kind = 'added'
            elif previous.get(flag):
                kind = 'restored'
            else:
                kind = 'updated'
            changes[key] = {'kind': kind, 'title': (current or previous)['title']}
        result[collection] = changes
    return result


def describe(archive, row, actor, *, detail=True, records=None):
    records = archive.records() if records is None else records
    head = archive.head(row.branch, records)
    editable = can_edit(archive, records, row, actor)
    from . import merge_tasks
    result = {key: getattr(row, key) for key in ('title', 'branch', 'base_commit', 'target_commit', 'merge_source_branch', 'merge_source_commit',
              'revision', 'status', 'review_required', 'result_commit')}
    result.update(id=str(row.pk), paper_id=str(row.paper_id), owner_id=str(row.owner_id), actor=row.actor,
        review_url=review_url(row), created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat(),
        stale=row.status in OPEN and (head['id'] != row.target_commit or merge_tasks.stale(archive, row, records)),
        can_edit=editable, can_approve=(merge_tasks.can_publish(records, row, actor) if row.merge_source_branch else editable) and actor.get('kind') == 'human')
    result['can_delete'] = (actor.get('kind') == 'human' and owner_id(actor) == str(row.owner_id)
        and not row.merge_source_branch and row.status in (*OPEN, 'closed') and not row.result_commit)
    if detail:
        state, conflicts = comparison(archive, row, records)
        if row.merge_source_branch:
            for item in conflicts:
                item['can_resolve'] = merge_tasks.can_choose(records, row, actor, item)
        # Convert the normalized retained PDF back for the ordinary evidence viewer.
        if state.get('manuscript') and 'retained_pdf' in state['manuscript']:
            state['manuscript'] = state['manuscript']['retained_pdf']
        base = next(r for r in records if r['id'] == row.target_commit)
        result.update(state=state, draft_state=row.state, runs=row.runs, conflicts=conflicts,
            remaining=sum(c['resolution'] is None for c in conflicts), diff=diff(base['state'], state),
            changes=workspace_changes(base['state'], state),
            before_manuscript=base['state'].get('manuscript'),
            base_manuscript=next(r for r in records if r['id'] == row.base_commit)['state'].get('manuscript'),
            comments=[{'id': str(c.pk), 'revision': c.revision, 'actor': c.actor, 'body': c.body,
                       'created_at': c.created_at.isoformat()} for c in row.stagingcomment_set.all()],
            revisions=[{'revision': r.revision, 'action': r.action, 'actor': r.actor,
                        'created_at': r.created_at.isoformat()} for r in row.stagingrevision_set.all()])
    return result


def validate_draft(state):
    """Validate the evidence without requiring an unfinished manuscript to compile."""
    from .editing import document
    from .merging import validate_state
    value = copy.deepcopy(state)
    if (value.get('manuscript') or {}).get('source'):
        document(value['manuscript']['source'])
        value['manuscript'] = None
    validate_state(value)
    if len(canonical(state)) > 4 * 1024 * 1024:
        raise ArchiveError('The staged workspace is too large.')


def apply_commands(archive, row, actor, body, records, request):
    from .editing import document
    from .evidence import decode_uploads, referenced_files
    from .sections import apply_experiment, experiment_numbers, prepare_section_command
    commands = body.get('commands', [])
    if not isinstance(commands, list) or not commands or len(commands) > 100:
        raise ArchiveError('Provide between 1 and 100 staged changes.')
    state = copy.deepcopy(row.state)
    numbers = experiment_numbers(records)
    number = max([*numbers.values(), *(e.get('number', 0) for e in state['experiments'].values())], default=0)
    blobs = {}
    original = next(r for r in records if r['id'] == row.base_commit)['state']
    for command in commands:
        if not isinstance(command, dict):
            raise ArchiveError('Each staged change must be an object.')
        kind = command.get('type')
        if kind == 'paper':
            source = document(command.get('document'))
            state['manuscript'] = {'source': source}
            state['title'] = source['title']
            if 'description' in command:
                description = command['description']
                if not isinstance(description, str) or len(description) > 3000:
                    raise ArchiveError('Description must contain at most 3000 characters.')
                state['description'] = description
        elif kind == 'experiment':
            decoded = decode_uploads(command.get('uploads', []))
            for digest, (data, metadata) in decoded.items():
                if digest in state['artifacts'] and state['artifacts'][digest] != metadata:
                    raise ArchiveError('Uploaded bytes already have different retained metadata.')
                state['artifacts'][digest] = metadata
                blobs[digest] = data
            number += 1
            old = set(state['experiments'])
            apply_experiment(state, command, actor, number)
            item_id = command.get('id') or next(iter(set(state['experiments']) - old))
            evidence = state['experiments'][item_id].get('evidence', {'subsections': [], 'reproductions': {}})
            if set(decoded) - referenced_files(evidence):
                raise ArchiveError('Attach every uploaded file to this experiment.')
        elif kind == 'manuscript':
            from .editing import pdf_upload
            data, artifact = pdf_upload(command.get('pdf_base64'), command.get('name', 'paper.pdf'))
            state['artifacts'][artifact['sha256']] = artifact
            state['manuscript'] = artifact
            blobs[artifact['sha256']] = data
        elif kind == 'delete':
            from .auth import root_authorized
            require(request, 'deletions', staging=True)
            actor.delegated_capabilities = getattr(request, '_delegated_capabilities', set())
            if not root_authorized(actor):
                raise PermissionDenied('Only root or an explicitly authorized root agent may delete evidence.')
            if level(request, 'deletions') == 'approval':
                row.review_required = True
            apply_change(state, command, actor)
        elif kind in ('metadata', 'task', 'tab', 'tab_order', 'tab_remove', 'tab_experiments'):
            # Existing section links bind to the task's starting paper version.
            prepared = prepare_section_command(original, command, row.base_commit)
            apply_change(state, prepared, actor)
        else:
            raise ArchiveError('Unsupported staged change. Use paper, experiment, task or section commands.')
    validate_draft(state)
    for digest, data in blobs.items():
        immutable_write(archive.path / 'artifacts' / digest, data)
    row.state = state
    row.resolutions = {}
    row.status = 'draft'


def clean_run(value):
    if not isinstance(value, dict):
        raise ArchiveError('Provide a structured run report.')
    status = value.get('status')
    if status not in ('planned', 'running', 'completed', 'failed', 'cancelled'):
        raise ArchiveError('Invalid run status.')
    result = {'id': uid(value.get('id')), 'status': status}
    for key, limit in (('title', 240), ('command', 4000), ('environment', 4000), ('parameters', 4000),
                       ('job_id', 200), ('location', 2000), ('summary', 10000)):
        item = value.get(key, '')
        if not isinstance(item, str) or len(item) > limit or '\x00' in item:
            raise ArchiveError('Invalid run ' + key + '.')
        result[key] = item
    return result


def update(archive, request, actor, identity, body, key):
    require(request, 'content', staging=True)
    key, digest = uid(key), request_hash(actor, body)
    with archive.lock():
        records = archive.records()
        row = get_proposal(archive, identity)
        from . import merge_tasks
        action = body.get('action')
        root_decision = False
        if row.merge_source_branch and action == 'resolve':
            _, choices = comparison(archive, row, records)
            item = next((c for c in choices if c['id'] == body.get('conflict_id')), None)
            root_decision = bool(item and item.get('root_required') and merge_tasks.can_choose(records, row, actor, item))
        if not can_edit(archive, records, row, actor) and not root_decision:
            raise PermissionDenied('Only this branch owner and their authorized agents can edit its proposals.')
        previous = StagingRevision.objects.filter(proposal=row, request_id=key).first()
        if previous:
            if previous.request_hash != digest:
                raise Conflict('Request identifier reused for another staging action.')
            return row, next((r for r in records if r['id'] == row.result_commit), None)
        # File publication can succeed before a database write is retried.
        completed = next((r for r in records if r.get('staging', {}).get('id') == str(row.pk)), None)
        if completed:
            completion = completed['staging']
            if completed['request_id'] == key and completion['request_hash'] != digest:
                raise Conflict('Request identifier reused for another staging action.')
            if row.status != 'published':
                with transaction.atomic():
                    row.status, row.result_commit = 'published', completed['id']
                    row.revision += 1
                    row.save()
                    remember(row, completed['actor'], 'publish', completed['request_id'], completion['request_hash'])
            return row, completed
        if row.status not in OPEN:
            raise Conflict('This proposal is already closed.')
        if type(body.get('expected_revision')) is not int or body['expected_revision'] != row.revision:
            raise Conflict('The proposal changed. Reload it before saving; your draft has not been published.')
        head = archive.head(row.branch, records)
        if row.merge_source_branch and action in ('save', 'run'):
            raise ArchiveError('Resolve the branch comparison here. Use a content proposal for additional paper or experiment edits.')
        if row.merge_source_branch and action in ('edit_paper', 'resolve', 'submit', 'publish') and merge_tasks.stale(archive, row, records):
            raise Conflict('The source branch changed. Refresh the comparison and review the updated result.')
        if action == 'save':
            apply_commands(archive, row, actor, body, records, request)
            if 'title' in body:
                row.title = text_value(body['title'], 240)
        elif action == 'edit_paper':
            if not row.merge_source_branch:
                raise ArchiveError('Edit merged paper is only available for branch merge reviews.')
            require(request, 'conflicts', staging=True)
            if head['id'] != row.target_commit:
                raise Conflict('The branch changed. Refresh the comparison before editing the merged paper.')
            _, conflicts = comparison(archive, row, records)
            if any(c['resolution'] is None for c in conflicts):
                raise Conflict('Resolve every conflict before editing the combined paper.')
            from .editing import document
            source = document(body.get('document'))
            state, _ = branch_comparison(row, records)
            row.merge_paper = {'base': paper_state(state), 'document': source}
            row.resolutions = {key: value for key, value in row.resolutions.items() if not key.startswith(PAPER_REPAIR)}
            row.status = 'draft'
            if level(request, 'conflicts') == 'approval':
                row.review_required = True
        elif action == 'run':
            require(request, 'runs', staging=True)
            if level(request, 'runs') == 'approval':
                row.review_required = True
            run = clean_run(body.get('run'))
            row.runs = [item for item in row.runs if item['id'] != run['id']] + [run]
            if len(row.runs) > 100:
                raise ArchiveError('Use at most 100 run reports per proposal.')
            row.status = 'draft'
        elif action == 'refresh':
            if row.merge_source_branch:
                merge_tasks.refresh(archive, records, row, head)
            row.target_commit, row.resolutions, row.status = head['id'], {}, 'draft'
        elif action == 'resolve':
            if head['id'] != row.target_commit:
                raise Conflict('The branch changed. Refresh the proposal comparison first.')
            _, conflicts = comparison(archive, row, records)
            item = next((c for c in conflicts if c['id'] == body.get('conflict_id')), None)
            if not item:
                raise ArchiveError('Conflict is not part of this comparison.')
            decision = {'choice': body.get('choice'), 'value': body.get('value'), 'actor': dict(actor)}
            if row.merge_source_branch:
                require(request, 'conflicts', staging=True)
                if not merge_tasks.can_choose(records, row, actor, item):
                    raise PermissionDenied('This conflict requires an authorized reviewer.')
                if item.get('root_required'):
                    require(request, 'deletions', staging=True)
                    from .auth import attribution, root_authorized
                    actor = attribution(request)
                    if not root_authorized(actor):
                        raise PermissionDenied('Only root or its authorized agents may review removals or restorations.')
                    decision['root_authorized'] = True
                if any(level(request, cap) == 'approval' for cap in ('conflicts', 'deletions') if cap == 'conflicts' or item.get('root_required')):
                    row.review_required = True
            row.resolutions = {**row.resolutions, item['id']: decision}
            comparison(archive, row, records)
            row.status = 'draft'
        elif action == 'submit':
            if head['id'] != row.target_commit:
                raise Conflict('The branch changed. Refresh and review the updated proposal first.')
            state, conflicts = comparison(archive, row, records)
            if any(c['resolution'] is None for c in conflicts):
                raise Conflict('Resolve every conflict before submitting for review.')
            assembled(archive, state, row.target_commit)
            row.status = 'ready'
        elif action in ('request_changes', 'reject'):
            if actor.get('kind') != 'human':
                raise PermissionDenied('Only the human owner can request changes or reject a proposal.')
            if row.merge_source_branch and action == 'request_changes' and not merge_tasks.can_publish(records, row, actor):
                raise PermissionDenied('Only the destination owner may request changes for this merge.')
            row.status = 'changes_requested' if action == 'request_changes' else 'closed'
        elif action == 'publish':
            if row.merge_source_branch:
                if not merge_tasks.can_publish(records, row, actor):
                    raise PermissionDenied('Only the destination branch owner and their authorized agents may merge into it.')
                if body.get('expected_source') != row.merge_source_commit:
                    raise Conflict('Confirm the exact source version being merged.')
                if isinstance(request.auth, Agent):
                    if level(request, 'merges') == 'approval':
                        raise PermissionDenied('This merge requires human review and publication.')
                    require(request, 'merges')
            if isinstance(request.auth, Agent):
                require(request, 'publish')
                if row.review_required or level(request, 'content') == 'approval':
                    raise PermissionDenied('This task requires human review; the agent cannot approve or publish it.')
            if head['id'] != row.target_commit or body.get('expected_head') != head['id']:
                raise Conflict('The branch changed. Refresh and review the updated proposal before publishing.')
            if body.get('confirmed') is not True:
                raise ArchiveError('Confirm this exact proposal revision before publishing.')
            if row.review_required and row.status != 'ready':
                raise Conflict('Submit a validated proposal for review before approval.')
            state, conflicts = comparison(archive, row, records)
            if any(c['resolution'] is None for c in conflicts):
                raise Conflict('Resolve every conflict before publishing.')
            if row.merge_source_branch:
                merge_tasks.validate_decisions(request, actor, row, conflicts)
            elif isinstance(request.auth, Agent):
                prior = head['state'].get('experiments', {})
                removes = any(item.get('deleted') != prior.get(identity, {}).get('deleted')
                              for identity, item in state.get('experiments', {}).items())
                if removes:
                    if level(request, 'deletions') != 'allowed':
                        raise PermissionDenied('Publishing experiment removal requires current deletion permission or human review.')
                    require(request, 'deletions')
            state, pdf = assembled(archive, state, row.target_commit)
            if not row.merge_source_branch and normalized(state) == normalized(head['state']):
                raise ArchiveError('There are no content changes to publish.')
            from .sections import experiment_numbers
            numbers = experiment_numbers(records)
            for item in state['experiments'].values():
                if item['id'] not in numbers:
                    numbers[item['id']] = max(numbers.values(), default=0) + 1
                item['number'] = numbers[item['id']]
            if pdf:
                immutable_write(archive.path / 'artifacts' / fingerprint(pdf), pdf)
            command = {'type': 'publish_staging', 'proposal_id': str(row.pk), 'revision': row.revision}
            parents, metadata = [head['id']], {}
            if row.merge_source_branch:
                parents.append(row.merge_source_commit)
                command['type'] = 'merge'
                metadata['merge'] = {'proposal_id': str(row.pk), 'base': row.base_commit,
                    'source_branch': row.merge_source_branch, 'target_branch': row.branch,
                    'reviewed_by': dict(actor), 'resolutions': row.resolutions, 'staging_revision': row.revision}
            completed = archive.append(records, row.branch, parents, state, actor,
                text_value(body.get('note'), 1000), key, command,
                staging={'id': str(row.pk), 'revision': row.revision, 'proposed_by': row.actor,
                         'review_required': row.review_required, 'request_hash': digest}, **metadata)
            row.status, row.result_commit = 'published', completed['id']
        else:
            raise ArchiveError('Unsupported staging action.')
        with transaction.atomic():
            row.revision += 1
            row.save()
            remember(row, actor, action, key, digest)
        return row, completed


def comment(archive, actor, identity, body, key):
    key = uid(key)
    with archive.lock():
        row = get_proposal(archive, identity)
        revision = body.get('revision')
        if type(revision) is not int or not StagingRevision.objects.filter(proposal=row, revision=revision).exists():
            raise ArchiveError('Choose a retained proposal revision for this comment.')
        message = text_value(body.get('body'), 10000)
        old = StagingComment.objects.filter(proposal=row, request_id=key).first()
        if old:
            if old.body != message or old.revision != revision or old.actor['id'] != actor['id']:
                raise Conflict('Request identifier reused for another comment.')
            return row
        StagingComment.objects.create(proposal=row, revision=revision, actor=dict(actor), body=message, request_id=key)
        return row


def delete_draft(archive, request, actor, identity, body, key):
    """Remove an unpublished draft from use while retaining its review history."""
    from django.db.models import Q
    from .models import ChatJob, StagingCredential
    if actor.get('kind') != 'human':
        raise PermissionDenied('Only the human draft owner can delete a saved draft.')
    if not isinstance(body, dict):
        raise ArchiveError('Provide the draft revision and deletion confirmation.')
    key, digest = uid(key), request_hash(actor, body)
    with archive.lock():
        row = get_proposal(archive, identity, include_deleted=True)
        if owner_id(actor) != str(row.owner_id):
            raise PermissionDenied('Only the draft owner can delete this saved draft.')
        prior = StagingRevision.objects.filter(proposal=row, request_id=key).first()
        if prior:
            if prior.action != 'delete' or prior.request_hash != digest:
                raise Conflict('Request identifier reused for another draft action.')
            return
        if row.merge_source_branch or row.status not in (*OPEN, 'closed') or row.result_commit:
            raise Conflict('Only unpublished content drafts can be deleted.')
        if any(record.get('staging', {}).get('id') == str(row.pk) for record in archive.records()):
            raise Conflict('This draft has already been committed and cannot be deleted.')
        if type(body.get('expected_revision')) is not int or body['expected_revision'] != row.revision:
            raise Conflict('The draft changed. Reload and review its latest revision before deleting.')
        if body.get('confirmed') is not True:
            raise ArchiveError('Confirm deletion of this saved draft.')
        if ChatJob.objects.filter(conversation__paper_id=archive.paper_id,
                status__in=('queued', 'running', 'waiting_input', 'waiting_approval')).filter(
                Q(proposal=row) | Q(context__proposal_id=str(row.pk))).exists():
            raise Conflict('An agent request is using this draft. Stop or finish it before deleting the draft.')
        with transaction.atomic():
            row.status = 'deleted'
            row.revision += 1
            row.save(update_fields=['status', 'revision', 'updated_at'])
            remember(row, actor, 'delete', key, digest)
            StagingCredential.objects.filter(proposal=row).delete()
