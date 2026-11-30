"""Structured three-way review. Never invent measurements or combine PDF bytes."""
import copy
from uuid import uuid4
from .archive import ArchiveError, Conflict, ancestors, branch_name, branch_heads, canonical, fingerprint, text_value, timestamp, uid

MISSING = object()


def common_base(records, target, source):
    shared = ancestors(records, target) & ancestors(records, source)
    by_id = {r['id']: r for r in records}
    # Keep only lowest common ancestors. Ambiguous criss-cross histories require
    # an explicit future strategy; choosing an arbitrary base could lose edits.
    lowest = [x for x in shared if not any(x != y and x in ancestors(records, y) for y in shared)]
    if len(lowest) != 1:
        raise ArchiveError('This history has multiple merge bases; automatic review is not supported')
    return by_id[lowest[0]]


def merge_states(base, target, source, resolutions=None):
    resolutions = resolutions or {}
    conflicts = []

    def conflict(path, b, t, s, kind='content', root=False):
        key = fingerprint(canonical(path))
        item = {'id': key, 'path': path, 'kind': kind, 'root_required': root,
                'base': None if b is MISSING else b, 'target': None if t is MISSING else t,
                'source': None if s is MISSING else s,
                'missing': {'base': b is MISSING, 'target': t is MISSING, 'source': s is MISSING}}
        choice = resolutions.get(key)
        item['resolution'] = choice
        conflicts.append(item)
        if not choice:
            return t if t is not MISSING else s
        if root and not ((choice['actor']['kind'] == 'human' and choice['actor'].get('deletion_admin')) or choice.get('root_delegated')):
            raise ArchiveError('Deletion decisions require the human root account')
        if choice['choice'] == 'target':
            selected = t
        elif choice['choice'] == 'source':
            selected = s
        elif choice['choice'] == 'custom' and kind == 'content' and isinstance(t, str) and isinstance(s, str) and path[-1] in ('title', 'description', 'question', 'summary', 'conclusions', 'owner', 'body'):
            selected = text_value(choice.get('value'), 10000)
        else:
            raise ArchiveError('Unsupported resolution choice for this conflict')
        if selected is MISSING:
            raise ArchiveError('A merge cannot physically erase a retained record')
        # A deletion/resurrection decision applies to the thread visibility, not
        # to the survival of independently appended replies from either parent.
        if kind == 'deletion' and path[0] == 'threads' and isinstance(selected, dict):
            selected = copy.deepcopy(selected)
            selected['comments'] = comment_union(path + ['comments'], b.get('comments', []) if isinstance(b, dict) else [], t.get('comments', []) if isinstance(t, dict) else [], s.get('comments', []) if isinstance(s, dict) else [])
        return selected

    def comment_union(path, b, t, s):
        def keyed(items):
            if not isinstance(items, list) or any(not isinstance(i, dict) or 'id' not in i for i in items):
                raise ArchiveError('Invalid comment collection')
            result = {i['id']: i for i in items}
            if len(result) != len(items):
                raise ArchiveError('Duplicate comment identity')
            return result
        bm, tm, sm = keyed(b), keyed(t), keyed(s)
        result = visit(path, bm, tm, sm)
        return sorted(result.values(), key=lambda item: (item['created_at'], item['id']))

    def visit(path, b, t, s):
        if (len(path)==2 and path[0]=='tabs' and isinstance(t,dict) and isinstance(s,dict)
                and t!=b and s!=b and bool(t.get('removed')) != bool(s.get('removed'))):
            return conflict(path,b,t,s,'section-removal')
        is_entity = len(path) == 2 and path[0] in ('threads', 'experiments')
        if is_entity and t != s and any(isinstance(v, dict) and v.get('deleted') for v in (b, t, s)):
            return conflict(path, b, t, s, 'deletion', True)
        if t == s:
            return copy.deepcopy(t) if t is not MISSING else MISSING
        # Resolve/reopen intent is explicit even when its Boolean value happens
        # to match the base. New replies concurrent with resolution need review.
        thread = len(path) == 2 and path[0] == 'threads' and all(isinstance(v, dict) for v in (b, t, s))
        resolution_conflict = thread and t['resolved'] != s['resolved'] and (
            (t.get('resolution') != b.get('resolution') and s.get('resolution') != b.get('resolution')) or
            (t['resolved'] and s['comments'] != b['comments']) or
            (s['resolved'] and t['comments'] != b['comments']))
        experiment_evidence = len(path) == 3 and path[0] == 'experiments' and path[-1] == 'evidence'
        atomic = path == ['manuscript'] or (path and path[-1] in ('actor', 'paper_link')) or experiment_evidence
        descend = isinstance(t, dict) and isinstance(s, dict) and not atomic
        if not resolution_conflict and not descend and t == b:
            return copy.deepcopy(s) if s is not MISSING else MISSING
        if not resolution_conflict and not descend and s == b:
            return copy.deepcopy(t) if t is not MISSING else MISSING
        if t is MISSING or s is MISSING:
            return conflict(path, b, t, s, 'record', path[0] in ('threads', 'experiments'))
        if path == ['manuscript']:
            return conflict(path, b, t, s, 'manuscript')
        if path and path[-1] == 'paper_link':
            return conflict(path, b, t, s, 'paper-link')
        if experiment_evidence:
            return conflict(path, b, t, s, 'experiment-evidence')
        if path and path[-1] == 'actor':
            return conflict(path, b, t, s, 'attribution')
        if path and path[-1] == 'metrics':
            return conflict(path, b, t, s, 'measurements')
        if len(path) == 3 and path[0] == 'threads' and path[-1] == 'comments' and isinstance(t, list) and isinstance(s, list):
            return comment_union(path, [] if b is MISSING else b, t, s)
        if all(isinstance(v, dict) for v in (t, s)) and (isinstance(b, dict) or b is MISSING):
            bm = {} if b is MISSING else b
            result = {}
            for key in sorted(set(bm) | set(t) | set(s)):
                if resolution_conflict and key in ('resolved', 'resolution'):
                    continue
                value = visit(path + [key], bm.get(key, MISSING), t.get(key, MISSING), s.get(key, MISSING))
                if value is not MISSING:
                    result[key] = value
            if resolution_conflict:
                result['resolved'] = conflict(path + ['resolved'], b['resolved'], t['resolved'], s['resolved'], 'discussion-status')
                selected = t if result['resolved'] == t['resolved'] else s
                if 'resolution' in selected:
                    result['resolution'] = copy.deepcopy(selected['resolution'])
            return result
        return conflict(path, b, t, s)

    state = visit([], base, target, source)
    return state, conflicts


def validate_state(state):
    from .sections import validate_sections
    validate_sections(state)
    text_value(state['title'], 240)
    if len(state['description']) > 3000:
        raise ArchiveError('Description is too long')
    artifact = state.get('manuscript')
    if artifact and state['artifacts'].get(artifact['sha256']) != artifact:
        raise ArchiveError('Manuscript must reference a retained artifact')
    for experiment in state['experiments'].values():
        text_value(experiment['title'], 240)
        text_value(experiment['question'], 3000)
    for task in state['tasks'].values():
        text_value(task['title'], 240)
        text_value(task['owner'], 100)
    for thread in state['threads'].values():
        from .comments import validate_recipient_snapshot
        for comment in thread['comments']:
            if 'recipient' in comment:
                validate_recipient_snapshot(comment['recipient'])
        target = thread['target']
        if target['kind'] in ('experiment', 'task'):
            collection = state['experiments' if target['kind'] == 'experiment' else 'tasks']
            if target['id'] not in collection:
                raise ArchiveError('Discussion refers to a missing target')
        version = target.get('paper_version')
        if version and version not in state['artifacts']:
            raise ArchiveError('Discussion refers to a missing manuscript')


class MergeReview:
    def __init__(self, archive):
        self.archive = archive

    def list(self, records=None):
        records = self.archive.records() if records is None else records
        heads = branch_heads(records)
        completed = {r['merge']['proposal_id']: r for r in records if r.get('merge')}
        proposals = []
        for head in heads.values():
            if not head.get('proposal'):
                continue
            p = head['proposal']
            merged = completed.get(p['id'])
            stale = heads[p['source_branch']]['id'] != p['source_head'] or heads[p['target_branch']]['id'] != p['target_head']
            proposals.append({**p, 'review_head': head['id'], 'review_branch': head['branch'], 'status': 'merged' if merged else ('cancelled' if p.get('cancelled') else ('stale' if stale else 'open')), 'merged_commit': merged['id'] if merged else None, 'actor': head['actor'], 'updated_at': head['created_at']})
        if self.archive.database_discussions and proposals:
            from .discussions import ensure_migrated, materialize
            values = ensure_migrated(self.archive, records)
            for proposal in proposals:
                threads = materialize(values, ancestors(records, proposal['review_head']))
                proposal['discussion'] = [comment for thread in threads.values()
                    if thread['target'] == {'kind':'review', 'id':proposal['id']} and not thread.get('deleted')
                    for comment in thread['comments']]
        return proposals

    def plan(self, records, proposal, resolutions=None):
        by_id = {r['id']: r for r in records}
        states = [by_id[proposal[name]]['state'] for name in ('base', 'target_head', 'source_head')]
        if self.archive.database_discussions:
            states = [{**state, 'threads': {}} for state in states]
        return merge_states(*states, proposal['resolutions'] if resolutions is None else resolutions)

    def detail(self, proposal_id):
        records = self.archive.records()
        proposal = next((p for p in self.list(records) if p['id'] == uid(proposal_id)), None)
        if not proposal:
            raise ArchiveError('Merge proposal does not exist')
        state, conflicts = self.plan(records, proposal)
        target = next(r for r in records if r['id'] == proposal['target_head'])['state']
        return {**proposal, 'conflicts': conflicts, 'unresolved': sum(c['resolution'] is None for c in conflicts), 'changed_sections': [key for key in state if state[key] != target.get(key)], 'state': state}

    def create(self, source, target, source_head, target_head, actor, note, request_id):
        source, target = branch_name(source), branch_name(target)
        if source == target:
            raise ArchiveError('Choose two different branches')
        command = {'type': 'merge_proposal', 'source': source, 'target': target, 'source_head': source_head, 'target_head': target_head}
        with self.archive.lock():
            records = self.archive.records()
            # Request identity belongs to the target, independent of the random
            # staging branch chosen on the first accepted attempt.
            old = self.archive.retry(records, request_id, actor, note, command, target)
            if old:
                return old
            s, t = self.archive.head(source, records), self.archive.head(target, records)
            if s['id'] != source_head or t['id'] != target_head:
                raise Conflict('A branch changed. Refresh before opening the merge review.')
            if source_head in ancestors(records, target_head):
                raise ArchiveError('The source is already included in the target history')
            base = common_base(records, target_head, source_head)
            proposal_id = str(uuid4())
            proposal = {'id': proposal_id, 'source_branch': source, 'target_branch': target, 'source_head': source_head, 'target_head': target_head, 'base': base['id'], 'resolutions': {}, 'discussion': [], 'rationale': text_value(note, 1000)}
            state, _ = self.plan(records, proposal)
            validate_state(state)
            # Store the retry scope separately because this commit advances the
            # review branch while the request is scoped to its integration target.
            return self.archive.append(records, 'review/' + proposal_id, [target_head, source_head], state, actor, note, request_id, command, proposal=proposal, request_scope=target)

    def update(self, proposal_id, expected_review, action, payload, actor, note, request_id):
        proposal_id = uid(proposal_id)
        branch = 'review/' + proposal_id
        command = {'type': 'merge_' + str(action), 'proposal_id': proposal_id, 'expected_review': expected_review, 'payload': payload}
        with self.archive.lock():
            records = self.archive.records()
            old = self.archive.retry(records, request_id, actor, note, command, branch)
            if old:
                return old
            review = self.archive.head(branch, records)
            if review['id'] != expected_review:
                raise Conflict('The merge review changed. Refresh before saving.')
            p = copy.deepcopy(review['proposal'])
            status = next(p for p in self.list(records) if p['id'] == proposal_id)['status']
            if status in ('merged', 'cancelled'):
                raise Conflict('This merge review is already closed')
            parents = [review['id']]
            if action == 'refresh':
                source = self.archive.head(p['source_branch'], records)
                target = self.archive.head(p['target_branch'], records)
                p.update(source_head=source['id'], target_head=target['id'], base=common_base(records, target['id'], source['id'])['id'], resolutions={})
                parents.extend(x for x in [target['id'], source['id']] if x not in parents)
            elif action == 'comment':
                p['discussion'].append({'id': str(uuid4()), 'body': text_value(payload.get('body')), 'actor': actor, 'created_at': timestamp()})
            elif action == 'cancel':
                p['cancelled'] = True
            elif action == 'resolve':
                if status == 'stale':
                    raise Conflict('Branch heads changed. Refresh the proposal; old choices must be reviewed again.')
                _, conflicts = self.plan(records, p)
                conflict = next((c for c in conflicts if c['id'] == payload.get('conflict_id')), None)
                if not conflict:
                    raise ArchiveError('Conflict does not exist')
                from .auth import root_authorized
                if conflict['root_required'] and not root_authorized(actor, 'deletions'):
                    raise ArchiveError('Root authority is required for deletion or restoration decisions')
                p['resolutions'][conflict['id']] = {'choice': payload.get('choice'), 'value': payload.get('value'), 'reason': text_value(payload.get('reason'), 1000), 'actor': actor, 'at': timestamp(), 'root_delegated': bool(root_authorized(actor, 'deletions'))}
            else:
                raise ArchiveError('Unsupported merge review action')
            state, _ = self.plan(records, p)
            validate_state(state)
            return self.archive.append(records, branch, parents, state, actor, note, request_id, command, proposal=p)

    def complete(self, proposal_id, expected_review, expected_source, expected_target, confirmed, actor, note, request_id):
        proposal_id = uid(proposal_id)
        command = {'type': 'merge', 'proposal_id': proposal_id, 'expected_review': expected_review, 'source_head': expected_source, 'target_head': expected_target, 'confirmed': confirmed}
        with self.archive.lock():
            records = self.archive.records()
            review = self.archive.head('review/' + proposal_id, records)
            p = review['proposal']
            old = self.archive.retry(records, request_id, actor, note, command, p['target_branch'])
            if old:
                return old
            from .branch_policy import can_edit_branch, BranchPermissionDenied
            if not can_edit_branch(records, p['target_branch'], actor):
                raise BranchPermissionDenied('Only the destination owner and authorized agents may complete this merge.')
            if confirmed is not True:
                raise ArchiveError('Explicitly confirm the reviewed merge result.')
            if review['id'] != expected_review or p['source_head'] != expected_source or p['target_head'] != expected_target:
                raise Conflict('The reviewed revision changed. Refresh the merge review.')
            status = next(q for q in self.list(records) if q['id'] == proposal_id)['status']
            if status != 'open':
                raise Conflict('This proposal is stale or closed. Refresh before merging.')
            state, conflicts = self.plan(records, p)
            if any(c['resolution'] is None for c in conflicts):
                raise Conflict('Resolve every conflict before merging')
            validate_state(state)
            from .conflicts import assembled, normalized
            from .archive import immutable_write
            threads = state['threads']
            state, pdf = assembled(self.archive, normalized(state), expected_target)
            state['threads'] = threads
            if pdf:
                immutable_write(self.archive.path / 'artifacts' / fingerprint(pdf), pdf)
            return self.archive.append(records, p['target_branch'], [expected_target, expected_source, expected_review], state, actor, note, request_id, command, merge={'proposal_id': proposal_id, 'review_head': expected_review, 'base': p['base'], 'source_branch': p['source_branch'], 'target_branch': p['target_branch'], 'reviewed_by': actor, 'resolutions': p['resolutions']})
