"""Commit-anchored discussion events. Comment writes never publish content commits."""
import copy
from contextlib import contextmanager
import fcntl
import re
from uuid import UUID, uuid4, uuid5

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .archive import ArchiveError, Conflict, ancestors, branch_name, canonical, fingerprint, parents_of, text_value, timestamp, uid
from .comments import GENERAL, resolve_recipient, validate_recipient_snapshot
from .models import DiscussionEvent, DiscussionLog, PaperUpstream

NAMESPACE = UUID('50481ddf-49a4-4676-98c3-884560077829')


@contextmanager
def locked(archive):
    # Separate from the content publication lock: a comment cannot stale a draft.
    archive.private.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (archive.private / (archive.paper_id + '.discussions.lock')).open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        with transaction.atomic():
            log, _ = DiscussionLog.objects.select_for_update().get_or_create(paper_id=archive.paper_id)
            yield log


def events(log):
    return list(DiscussionEvent.objects.filter(paper=log).values_list('value', flat=True))


def append(log, thread, commit, branch, request_id, request_hash, when, legacy=False):
    event_id = str(uuid5(NAMESPACE, f'{log.pk}:{request_id}'))
    value = {'id': event_id, 'paper_id': str(log.pk), 'sequence': log.revision + 1,
             'commit_id': commit, 'branch': branch, 'request_id': request_id,
             'request_hash': request_hash, 'created_at': when, 'legacy': legacy,
             'thread': copy.deepcopy(thread)}
    value['hash'] = fingerprint(canonical(value))
    DiscussionEvent.objects.create(id=event_id, paper=log, sequence=value['sequence'],
                                   request_id=request_id, value=value)
    log.revision = value['sequence']
    log.save(update_fields=['revision'])
    return value


def migrate_locked(archive, log, records):
    """Import historical changes once, retaining branch-specific legacy snapshots."""
    previous = {r['id']: r for r in records}
    known = {e['thread']['id']: e['thread'] for e in events(log)}
    for record in records:
        if record['sequence'] <= log.imported_sequence:
            continue
        if record.get('discussion_storage') != 'database':
            parents = parents_of(record)
            before = previous[parents[0]]['state'].get('threads', {}) if parents else {}
            after = record['state'].get('threads', {})
            for tid in sorted(set(before) | set(after)):
                if before.get(tid) == after.get(tid):
                    continue
                thread = copy.deepcopy(after.get(tid) or {**before[tid], 'deleted': {'reason': 'Absent in retained snapshot'}})
                origin = known.get(tid, {}).get('commit_id', record['id'])
                thread.update(commit_id=origin, branch=known.get(tid, {}).get('branch', record['branch']))
                for comment in thread['comments']:
                    old = next((c for c in known.get(tid, {}).get('comments', []) if c['id'] == comment['id']), {})
                    comment.setdefault('commit_id', old.get('commit_id', record['id']))
                    comment.setdefault('branch', old.get('branch', record['branch']))
                    comment.setdefault('recipient', dict(GENERAL))
                key = str(uuid5(NAMESPACE, f'legacy:{archive.paper_id}:{record["id"]}:{tid}'))
                append(log, thread, record['id'], record['branch'], key,
                       fingerprint(canonical(thread)), record['created_at'], legacy=True)
                known[tid] = thread
            proposal = record.get('proposal')
            if proposal and proposal.get('discussion'):
                tid = str(uuid5(NAMESPACE, 'review:' + archive.paper_id + ':' + proposal['id']))
                comments = copy.deepcopy(proposal['discussion'])
                if [c['id'] for c in comments] != [c['id'] for c in known.get(tid, {}).get('comments', [])]:
                    thread = {'id': tid, 'target': {'kind': 'review', 'id': proposal['id']}, 'resolved': False,
                              'commit_id': known.get(tid, {}).get('commit_id', record['id']),
                              'branch': record['branch'], 'comments': comments}
                    for comment in comments:
                        old = next((c for c in known.get(tid, {}).get('comments', []) if c['id'] == comment['id']), {})
                        comment.update(commit_id=old.get('commit_id', record['id']), branch=record['branch'])
                        comment.setdefault('recipient', dict(GENERAL))
                    key = str(uuid5(NAMESPACE, f'legacy-review:{archive.paper_id}:{record["id"]}'))
                    append(log, thread, record['id'], record['branch'], key, fingerprint(canonical(thread)), record['created_at'], legacy=True)
                    known[tid] = thread
        log.imported_sequence = record['sequence']
    log.save(update_fields=['imported_sequence'])


def ensure_migrated(archive, records=None):
    records = archive.records() if records is None else records
    current = DiscussionLog.objects.filter(pk=archive.paper_id).first()
    if current and current.imported_sequence >= (records[-1]['sequence'] if records else 0):
        return events(current)
    with locked(archive) as log:
        migrate_locked(archive, log, records)
        return events(log)


def context(archive, records, branch, commit=None):
    branch = branch_name(branch, internal=True)
    head = archive.head(branch, records)
    commit = commit or head['id']
    if not isinstance(commit, str) or commit not in ancestors(records, head['id']):
        raise ArchiveError('Comment commit must belong to the selected branch history.')
    record = next(r for r in records if r['id'] == commit)
    return branch, record, ancestors(records, commit)


def materialize(values, reachable):
    threads = {}
    for event in values:
        thread = event['thread']
        if (event['commit_id'] if event['legacy'] else thread['commit_id']) in reachable:
            threads[thread['id']] = {**copy.deepcopy(thread), 'version': event['id']}
    return threads


def read(archive, branch, commit=None, *, viewer=None, include_activity=True):
    records = archive.records()
    branch, record, reachable = context(archive, records, branch, commit)
    values = ensure_migrated(archive, records)
    from .upstream import discussion_status
    from .anchors import for_revision
    threads = materialize(values, reachable)
    activity = {}
    if include_activity:
        from .agent_inbox import public_status
        from .models import AgentInboxRequest
        ids=['comment:'+c['id'] for t in threads.values() for c in t['comments']]
        for row in AgentInboxRequest.objects.filter(paper_id=archive.paper_id,source_id__in=ids).select_related('agent__owner','job__proposal','proposal'):
            activity.setdefault(row.source_id,[]).append(public_status(row,viewer))
    for thread in threads.values():
        for comment in thread['comments']:
            if include_activity: comment['agent_requests']=activity.get('comment:'+comment['id'],[])
        if thread.get("anchor"):
            thread["display_anchor"] = for_revision(thread, record, reachable)
    if not branch.startswith('review/'):
        threads = {tid:t for tid,t in threads.items() if t['target']['kind'] != 'review'}
    return {'paper_id': archive.paper_id, 'branch': branch, 'commit_id': record['id'],
            'revision': values[-1]['sequence'] if values else 0,
            'threads': threads, 'backup': discussion_status(archive.paper_id)}


def target_for(record, target):
    if target is None:
        target = {'kind': 'paper', 'id': 'paper'}
    if not isinstance(target, dict):
        raise ArchiveError('Invalid comment target.')
    kind, identity = target.get('kind'), target.get('id')
    state = record['state']
    if kind == 'paper' and identity == 'paper':
        return {'kind': kind, 'id': identity, 'paper_version': (state.get('manuscript') or {}).get('sha256')}
    if kind in ('experiment', 'task'):
        item = state['experiments' if kind == 'experiment' else 'tasks'].get(uid(identity))
        if not item or item.get('deleted'):
            raise ArchiveError('Comment target is not present at this commit.')
    elif kind == 'tab':
        from .sections import BUILTIN_TABS
        if identity not in BUILTIN_TABS and (not isinstance(identity, str) or identity not in state.get('tabs', {})):
            raise ArchiveError('Comment tab is not present at this commit.')
    elif kind == 'review':
        if record.get('proposal', {}).get('id') != uid(identity):
            raise ArchiveError('Comment does not belong to this merge review.')
    else:
        raise ArchiveError('Unsupported comment target.')
    return {'kind': kind, 'id': identity}


def write(archive, branch, commit, command, actor, request_id, *, authorize=None, on_accept=None):
    if not isinstance(command, dict):
        raise ArchiveError('Expected a comment command.')
    request_id = uid(request_id)
    records = archive.records()
    branch, record, reachable = context(archive, records, branch, commit)
    digest = fingerprint(canonical({'branch': branch, 'commit': record['id'], 'command': command, 'actor': actor['id']}))
    with locked(archive) as log:
        migrate_locked(archive, log, records)
        if authorize is not None: authorize()
        retry = DiscussionEvent.objects.filter(paper=log, request_id=request_id).first()
        if retry:
            if retry.value['request_hash'] != digest:
                raise Conflict('Request identifier reused for a different comment operation.')
            return copy.deepcopy(retry.value)
        values = events(log)
        threads = materialize(values, reachable)
        kind = command.get('type')
        thread_id = command.get('thread_id') if kind == 'comment' else command.get('id')
        if kind == 'comment' and not thread_id and isinstance(command.get('target'), dict) and command['target'].get('kind') == 'review':
            # A merge review has one conversation. Select it under the append
            # lock, keeping concurrent replies and retry envelopes consistent.
            target = target_for(record, command['target'])
            thread_id = next((tid for tid, value in threads.items()
                              if value['target'] == target and not value.get('deleted')), None)
        thread = threads.get(uid(thread_id)) if thread_id else None
        if thread_id and (not thread or thread.get('deleted')):
            raise ArchiveError('Discussion is not available in this branch history.')
        if thread:
            # An older content view may predate legacy replies/resolutions. New
            # discussion writes must retain the latest thread and every reply.
            related = [e for e in values if e['thread']['id'] == thread['id']]
            latest = related[-1]
            thread = {**copy.deepcopy(latest['thread']), 'version': latest['id']}
            if thread.get('deleted'):
                raise ArchiveError('This discussion has been deleted.')
            comments = {}
            for event in related:
                for comment in event['thread']['comments']:
                    comments.setdefault(comment['id'], copy.deepcopy(comment))
            thread['comments'] = list(comments.values())
        now = timestamp()
        if kind == 'comment':
            if 'anchor' in command and thread:
                raise ArchiveError('Reply to the existing location; use reanchor to change its attachment.')
            if not thread:
                thread = {'id': str(uuid4()), 'target': target_for(record, command.get('target')),
                          'commit_id': record['id'], 'branch': branch, 'resolved': False, 'comments': []}
                if 'anchor' in command:
                    from .anchors import location
                    if thread['target']['kind'] != 'paper':
                        raise ArchiveError('Passage and area locations belong to paper comments.')
                    thread['anchor'] = location(command['anchor'], record)
            thread['comments'].append({'id': str(uuid4()), 'body': text_value(command.get('body')),
                'actor': dict(actor), 'recipient': resolve_recipient(archive.paper_id, command.get('recipient')),
                'created_at': now, 'commit_id': record['id'], 'branch': branch})
        elif kind == 'reanchor' and thread:
            from .anchors import location
            if thread['target']['kind'] != 'paper' or not thread.get('anchor'):
                raise ArchiveError('Choose a paper discussion with an existing location.')
            if command.get('expected_version') != thread['version']:
                raise Conflict('The discussion changed. Read its latest location and replies before reattaching.')
            thread.setdefault('anchor_updates', []).append({'location': location(command.get('anchor'), record),
                'actor': dict(actor), 'at': now})
        elif kind in ('resolve', 'delete') and thread:
            expected = command.get('expected_version')
            if expected is not None and expected != thread['version']:
                raise Conflict('The discussion changed. Review its latest replies and try again.')
            if kind == 'resolve':
                if type(command.get('resolved')) is not bool:
                    raise ArchiveError('Choose whether to resolve or reopen the discussion.')
                thread['resolved'] = command['resolved']
                thread['resolution'] = {'value': command['resolved'], 'actor': dict(actor), 'at': now, 'commit_id': record['id']}
            else:
                from .auth import root_authorized
                if command.get('kind') != 'comment' or not root_authorized(actor):
                    from .branch_policy import BranchPermissionDenied
                    raise BranchPermissionDenied('Only human root can delete a discussion.')
                thread['deleted'] = {'actor': dict(actor), 'at': now, 'reason': text_value(command.get('reason'), 1000), 'commit_id': record['id']}
        else:
            raise ArchiveError('Unsupported comment operation.')
        thread.pop('version', None)
        accepted = append(log, thread, record['id'], branch, request_id, digest, now)
        if kind == 'comment':
            from .agent_inbox import enqueue_comment
            enqueue_comment(archive.paper_id, thread, thread['comments'][-1])
            from .email_notifications import enqueue_comment as email_comment
            email_comment(archive.paper_id, thread, thread['comments'][-1])
        if on_accept is not None: on_accept(accepted)
        # Database save and outgoing notification are one transaction.
        PaperUpstream.objects.filter(paper_id=archive.paper_id, removed_at=None).exclude(git_url='').update(
            requested_discussion_revision=log.revision, next_attempt_at=timezone.now())
        return accepted


def export(archive, records=None):
    records = archive.records() if records is None else records
    values = ensure_migrated(archive, records)
    retained = {record['id'] for record in records}
    cutoff = next((i for i, event in enumerate(values) if event['commit_id'] not in retained), len(values))
    return {'schema': 1, 'paper_id': archive.paper_id, 'events': values[:cutoff]}


def validate_export(bundle, records):
    """Validate imported discussion data without trusting authors as local accounts."""
    try:
        if set(bundle) != {'schema', 'paper_id', 'events'} or bundle['schema'] != 1:
            raise ValueError('schema')
        paper_id = uid(bundle['paper_id'])
        if not records or paper_id != records[0]['paper_id'] or not isinstance(bundle['events'], list):
            raise ValueError('paper')
        by_id = {r['id']: r for r in records}
        seen, requests = set(), set()
        anchor_origins, anchor_histories = {}, {}
        for seq, event in enumerate(bundle['events'], 1):
            if set(event) != {'id', 'paper_id', 'sequence', 'commit_id', 'branch', 'request_id', 'request_hash', 'created_at', 'legacy', 'thread', 'hash'}:
                raise ValueError('fields')
            if event['paper_id'] != paper_id or event['sequence'] != seq or type(event['legacy']) is not bool:
                raise ValueError('sequence')
            if fingerprint(canonical({k:v for k,v in event.items() if k != 'hash'})) != event['hash']:
                raise ValueError('checksum')
            identity, request = uid(event['id']), uid(event['request_id'])
            if identity != str(uuid5(NAMESPACE, f'{paper_id}:{request}')):
                raise ValueError('event identity')
            if identity in seen or request in requests or not re.fullmatch('[a-f0-9]{64}', event['request_hash']):
                raise ValueError('identity')
            seen.add(identity); requests.add(request)
            record = by_id[event['commit_id']]
            if event['commit_id'] not in ancestors(records, next(r for r in reversed(records) if r['branch'] == event['branch'])['id']):
                raise ValueError('branch')
            if not parse_datetime(event['created_at']):
                raise ValueError('date')
            thread = event['thread']
            uid(thread['id'])
            origin = by_id[thread['commit_id']]
            if thread['target']['kind'] != 'review':
                # Legacy snapshots can retain a deleted target; its original state still exists.
                target = thread['target']; kind = target['kind']
                if kind == 'paper':
                    if target['id'] != 'paper': raise ValueError('paper target')
                elif kind in ('experiment', 'task'):
                    if target['id'] not in origin['state']['experiments' if kind == 'experiment' else 'tasks']: raise ValueError('target')
                elif kind != 'tab': raise ValueError('target kind')
            elif origin.get('proposal', {}).get('id') != thread['target']['id']:
                raise ValueError('review target')
            if 'anchor' in thread:
                from .anchors import validate_retained
                if thread['target']['kind'] != 'paper' or thread['anchor']['commit_id'] != thread['commit_id']:
                    raise ValueError('anchor origin')
                validate_retained(thread['anchor'], by_id)
                if thread['id'] in anchor_origins and anchor_origins[thread['id']] != thread['anchor']:
                    raise ValueError('changed anchor origin')
                anchor_origins[thread['id']] = thread['anchor']
                updates = thread.get('anchor_updates', [])
                if not isinstance(updates, list): raise ValueError('anchor updates')
                previous = anchor_histories.get(thread['id'], [])
                if updates[:len(previous)] != previous: raise ValueError('changed anchor history')
                anchor_histories[thread['id']] = updates
                for update in updates:
                    if set(update) != {'location', 'actor', 'at'}: raise ValueError('anchor update fields')
                    validate_retained(update['location'], by_id)
                    text_value(update['actor']['id'], 100); text_value(update['actor']['label'], 300)
                    if update['actor']['kind'] not in ('human', 'agent') or not parse_datetime(update['at']): raise ValueError('anchor attribution')
            elif thread.get('anchor_updates') or thread['id'] in anchor_origins:
                raise ValueError('missing anchor origin')
            if type(thread['resolved']) is not bool or not isinstance(thread['comments'], list):
                raise ValueError('thread')
            comment_ids = set()
            for comment in thread['comments']:
                cid = uid(comment['id'])
                if cid in comment_ids: raise ValueError('duplicate comment')
                comment_ids.add(cid)
                text_value(comment['body']); text_value(comment['actor']['id'], 100)
                text_value(comment['actor']['label'], 300)
                if comment['actor']['kind'] not in ('human','agent') or comment['commit_id'] not in by_id or not parse_datetime(comment['created_at']): raise ValueError('comment context')
                validate_recipient_snapshot(comment.get('recipient', GENERAL))
        return bundle
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration, ArchiveError) as error:
        raise ArchiveError('Invalid Papertrail discussion backup.') from error


def restore(archive, bundle, dry_run=False):
    records = archive.records()
    validate_export(bundle, records)
    if dry_run:
        local = list(DiscussionEvent.objects.filter(paper_id=archive.paper_id).values_list('value', flat=True))
        incoming = bundle['events']
        length = min(len(local), len(incoming))
        if local[:length] != incoming[:length]:
            raise Conflict('The discussion backup conflicts with local comment history; neither copy was overwritten.')
        return
    with locked(archive) as log:
        local = events(log)
        incoming = bundle['events']
        if local[:min(len(local), len(incoming))] != incoming[:min(len(local), len(incoming))]:
            raise Conflict('The discussion backup conflicts with local comment history; neither copy was overwritten.')
        if not dry_run:
            for event in incoming[len(local):]:
                DiscussionEvent.objects.create(id=event['id'], paper=log, sequence=event['sequence'], request_id=event['request_id'], value=event)
            log.revision = max(len(local), len(incoming))
            log.imported_sequence = records[-1]['sequence']
            log.save()
