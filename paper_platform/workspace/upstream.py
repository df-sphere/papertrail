"""Durable, per-paper outgoing Git synchronization. Never pulls or rewrites papers."""
import fcntl
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Greatest
from django.utils import timezone

from .archive import Archive, ArchiveError, branch_heads, canonical
from .models import PaperUpstream

logger = logging.getLogger(__name__)
BACKUP_REF = 'refs/heads/papertrail/archive'
DISCUSSION_REF = 'refs/heads/papertrail/discussions'


class PushError(Exception):
    pass


def validate_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        raise ArchiveError('Provide a Git URL, or leave it empty for local-only storage.')
    value = value.strip()
    if not value:
        return ''
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value) or value.startswith('-'):
        raise ArchiveError('Provide a valid HTTPS or SSH Git URL.')
    if settings.ALLOW_LOCAL_GIT_REMOTES and Path(value).is_absolute():
        return value
    try:
        parsed = urlsplit(value)
        if (parsed.scheme in ('https', 'ssh') and parsed.hostname and parsed.path not in ('', '/')
                and not parsed.password and not parsed.query and not parsed.fragment
                and (parsed.scheme == 'ssh' or not parsed.username)):
            return value
    except ValueError:
        pass
    if ('://' not in value and not value.startswith(('file:', 'ext:', 'http:', 'https:', 'ssh:'))
            and re.fullmatch(r'(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+:[A-Za-z0-9_./~-]+', value)):
        return value
    raise ArchiveError('Use an HTTPS or SSH repository URL without passwords or tokens. The service uses server-side Git credentials.')


def configure(archive, value, ssh_key=None):
    value = validate_url(value)
    if ssh_key and ssh_key.git_url != value:
        raise ArchiveError('The SSH key belongs to a different repository URL.')
    records = archive.records()
    sequence = records[-1]['sequence'] if records else 0
    with transaction.atomic():
        config, _ = PaperUpstream.objects.select_for_update().get_or_create(paper_id=archive.paper_id)
        if value != config.git_url or config.ssh_key_id != (ssh_key.pk if ssh_key else None):
            config.git_url = value
            config.ssh_key = ssh_key
            config.generation += 1
            config.branches = {}
            config.discussion_backup = {}
            config.checked_at = None
        config.requested_sequence = sequence
        config.next_attempt_at = timezone.now() if value else None
        config.save()
    return configuration(archive.paper_id)


def configuration(paper_id):
    config = PaperUpstream.objects.filter(paper_id=paper_id).first()
    return {'git_url': config.git_url if config else '',
            'ssh_key_id': str(config.ssh_key_id) if config and config.ssh_key_id else None,
            'interval_seconds': settings.UPSTREAM_SYNC_INTERVAL}


def enqueue(record):
    # No URL means deliberately local, not a failed push or an outstanding job.
    PaperUpstream.objects.filter(paper_id=record['paper_id'], removed_at=None).exclude(git_url='').update(
        requested_sequence=Greatest('requested_sequence', record['sequence']), next_attempt_at=timezone.now())


def branch_statuses(archive, records):
    config = PaperUpstream.objects.filter(paper_id=archive.paper_id).first()
    results = {}
    for name, head in branch_heads(records).items():
        if not config or not config.git_url or config.removed_at:
            results[name] = {'state': 'local_only', 'message': '', 'checked_at': None}
            continue
        saved = config.branches.get(name, {})
        state = saved.get('state', 'pending')
        message = saved.get('message', 'Waiting to push this branch.')
        if saved.get('local_commit') != head['git_commit']:
            state, message = 'pending', 'New local changes are waiting to be pushed.'
        elif (state == 'synchronized' and config.checked_at and
              timezone.now() - config.checked_at > timedelta(seconds=settings.UPSTREAM_SYNC_INTERVAL * 3)):
            state, message = 'pending', 'Waiting for the service to recheck upstream.'
        results[name] = {**saved, 'state': state, 'message': message,
                         'checked_at': config.checked_at.isoformat() if config.checked_at else None}
    return results


def discussion_status(paper_id):
    from .models import DiscussionLog
    config = PaperUpstream.objects.filter(paper_id=paper_id).first()
    revision = DiscussionLog.objects.filter(pk=paper_id).values_list('revision', flat=True).first() or 0
    if not config or not config.git_url or config.removed_at:
        return {'state': 'local_only', 'message': '', 'checked_at': None, 'revision': revision}
    status = dict(config.discussion_backup)
    if status.get('revision') != revision:
        status = {'state': 'pending', 'message': 'Comments are saved in the database and waiting for backup.'}
    elif (status.get('state') == 'synchronized' and config.checked_at and
          timezone.now() - config.checked_at > timedelta(seconds=settings.UPSTREAM_SYNC_INTERVAL * 3)):
        status['state'] = 'pending'
    return {**status, 'revision': revision, 'checked_at': config.checked_at.isoformat() if config.checked_at else None}


def prepare_discussions(archive, values):
    """Deterministic, separately recoverable backup; never updates a content ref."""
    parent = None
    for event in values:
        cache_ref = 'refs/papertrail/discussions/' + event['hash']
        cached = git(archive, 'for-each-ref', '--format=%(objectname)', cache_ref)
        if cached:
            parent = cached
            continue
        with tempfile.TemporaryDirectory(prefix='discussion-index-', dir=archive.private) as directory:
            env = {'GIT_INDEX_FILE': str(Path(directory) / 'index'),
                   'GIT_AUTHOR_NAME': 'Papertrail discussions', 'GIT_AUTHOR_EMAIL': 'discussions@paper.invalid',
                   'GIT_COMMITTER_NAME': 'Papertrail discussions', 'GIT_COMMITTER_EMAIL': 'discussions@paper.invalid',
                   'GIT_AUTHOR_DATE': event['created_at'], 'GIT_COMMITTER_DATE': event['created_at'],
                   'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
            git(archive, 'read-tree', parent if parent else '--empty', extra_env=env)
            def add(path, value):
                blob = git(archive, 'hash-object', '-w', '--stdin', data=canonical(value))
                git(archive, 'update-index', '--add', '--cacheinfo', '100644', blob, path, extra_env=env)
            if not parent:
                add('discussion.json', {'schema': 1, 'paper_id': archive.paper_id})
            add(f'events/{event["sequence"]:012d}-{event["id"]}.json', event)
            tree = git(archive, 'write-tree', extra_env=env)
            parent = git(archive, 'commit-tree', tree, *(['-p', parent] if parent else []),
                         data=('Discussion event ' + event['hash'] + '\n').encode(), extra_env=env)
            git(archive, 'update-ref', cache_ref, parent)
    if parent:
        git(archive, 'update-ref', DISCUSSION_REF, parent)
    return parent


def repository_command(repo, *args, data=None, extra_env=None, timeout=None, ssh_key=None):
    env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'never',
           'GIT_SSH_COMMAND': 'ssh -o BatchMode=yes -o ConnectTimeout=10',
           **(extra_env or {})}
    if ssh_key:
        from .ssh_keys import ssh_environment
        try:
            env.update(ssh_environment(ssh_key))
        except ArchiveError as error:
            raise PushError(str(error)) from error
    try:
        result = subprocess.run(['git', *(['--git-dir', str(repo)] if repo else []),
                                 '-c', 'protocol.ext.allow=never', *args], input=data,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                timeout=timeout or settings.UPSTREAM_GIT_TIMEOUT)
    except subprocess.TimeoutExpired as error:
        raise PushError('Upstream did not respond in time. The service will retry.') from error
    if result.returncode:
        detail = result.stderr.decode(errors='replace').lower()
        if 'host key verification failed' in detail or 'remote host identification has changed' in detail:
            raise PushError('SSH host verification failed. Ask the server administrator to verify the Git host fingerprint and update known_hosts before retrying.')
        if 'permission denied (publickey' in detail or 'no supported authentication methods' in detail:
            raise PushError('SSH authentication failed. Add this repository key’s public key to the Git provider with read and write access, then test again.')
        if 'non-fast-forward' in detail or 'fetch first' in detail or 'failed to push some refs' in detail:
            raise PushError('Upstream rejected the push. Check write access and conflicting remote commits; history will not be overwritten.')
        if 'atomic' in detail and ('support' in detail or 'failed' in detail):
            raise PushError('Upstream could not accept the atomic update. Check repository permissions and conflicting commits.')
        raise PushError('Could not synchronize with upstream. Check the repository URL, server credentials and network access.')
    return result.stdout


def git(archive, *args, **kwargs):
    return repository_command(archive.private / (archive.paper_id + '.git'), *args, **kwargs).decode().strip()


def prepare_snapshot(archive, records):
    """Keep original Git commit IDs and add a deterministic complete archive branch.

    Existing workspace commits reference separately retained artifacts. The archive
    branch preserves their actual bytes and immutable records without rewriting
    those commits. It can be rebuilt identically from the common archive.
    """
    heads = branch_heads(records)
    if any(name == 'papertrail' or name.startswith('papertrail/') for name in heads):
        raise PushError('A paper branch conflicts with the reserved papertrail/archive backup branch.')
    archive.rebuild_git(records)
    for name, record in heads.items():
        git(archive, 'update-ref', 'refs/heads/' + name, record['git_commit'])
    parent = None
    included = set()
    for record in records:
        cache_ref = 'refs/papertrail/snapshots/' + record['id']
        cached = git(archive, 'for-each-ref', '--format=%(objectname)', cache_ref)
        artifacts = record['state']['artifacts']
        if cached:
            parent = cached
            included.update(artifacts)
            continue
        with tempfile.TemporaryDirectory(prefix='sync-index-', dir=archive.private) as directory:
            env = {'GIT_INDEX_FILE': str(Path(directory) / 'index'),
                   'GIT_AUTHOR_NAME': 'Papertrail archive', 'GIT_AUTHOR_EMAIL': 'archive@paper.invalid',
                   'GIT_COMMITTER_NAME': 'Papertrail archive', 'GIT_COMMITTER_EMAIL': 'archive@paper.invalid',
                   'GIT_AUTHOR_DATE': record['created_at'], 'GIT_COMMITTER_DATE': record['created_at'],
                   'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
            git(archive, 'read-tree', parent if parent else '--empty', extra_env=env)
            def add(path, data):
                blob = git(archive, 'hash-object', '-w', '--stdin', data=data)
                git(archive, 'update-index', '--add', '--cacheinfo', '100644', blob, path, extra_env=env)
            if not parent:
                add('paper.json', canonical({'schema': 1, 'paper_id': archive.paper_id}))
            add(f'commits/{record["sequence"]:012d}-{record["id"]}.json', canonical(record))
            for digest in sorted(set(artifacts) - included):
                add('artifacts/' + digest, archive.artifact(digest, artifacts[digest]['size']))
            tree = git(archive, 'write-tree', extra_env=env)
            parent = git(archive, 'commit-tree', tree, *(['-p', parent] if parent else []),
                         data=('Archive record ' + record['id'] + '\n').encode(), extra_env=env)
            git(archive, 'update-ref', cache_ref, parent)
            included.update(artifacts)
    git(archive, 'update-ref', BACKUP_REF, parent)
    return heads, parent


def remote_heads(archive, url, **connection):
    result = git(archive, 'ls-remote', '--heads', '--', url, **connection)
    refs = {}
    for line in result.splitlines():
        parts = line.split('\t', 1)
        if len(parts) == 2 and re.fullmatch(r'[a-f0-9]{40,64}', parts[0]):
            refs[parts[1]] = parts[0]
    return refs


def sync_paper(paper_id):
    archive = Archive(paper_id)
    archive.private.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (archive.private / (archive.paper_id + '.sync.lock')).open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        config = PaperUpstream.objects.select_related('ssh_key').filter(paper_id=paper_id).first()
        if not config or not config.git_url or config.removed_at:
            return False
        generation, requested = config.generation, config.requested_sequence
        requested_discussion = config.requested_discussion_revision
        connection = {'ssh_key': config.ssh_key} if config.ssh_key_id else {}
        query = PaperUpstream.objects.filter(paper_id=paper_id, generation=generation)
        heads, metadata, observed = {}, None, {}
        discussion_sha, discussion_revision = None, 0
        error = ''
        try:
            # Keep network I/O outside the publication lock so drafts can commit.
            with archive.lock():
                records = archive.records()
                if not records:
                    raise PushError('The local paper has no committed state to synchronize.')
                heads, metadata = prepare_snapshot(archive, records)
            from .discussions import ensure_migrated
            values = ensure_migrated(archive, records)
            # Content can advance after the snapshot lock is released. Back up
            # only an event prefix whose commit anchors are included atomically.
            retained = {record['id'] for record in records}
            cutoff = next((i for i, event in enumerate(values) if event['commit_id'] not in retained), len(values))
            values = values[:cutoff]
            discussion_revision = values[-1]['sequence'] if values else 0
            discussion_sha = prepare_discussions(archive, values)
            query.update(branches={name: {'state': 'syncing', 'local_commit': record['git_commit'],
                                          'message': 'Pushing saved changes.'} for name, record in heads.items()},
                         discussion_backup={'state': 'syncing', 'revision': discussion_revision, 'message': 'Backing up comments.'})
            if not query.filter(git_url=config.git_url).exists():
                return False
            observed = remote_heads(archive, config.git_url, **connection)
            desired = {'refs/heads/' + name: record['git_commit'] for name, record in heads.items()}
            desired[BACKUP_REF] = metadata
            if discussion_sha:
                desired[DISCUSSION_REF] = discussion_sha
            if any(observed.get(ref) != sha for ref, sha in desired.items()):
                git(archive, 'push', '--atomic', '--porcelain', '--', config.git_url,
                    *(sha + ':' + ref for ref, sha in desired.items()), **connection)
            # Read the remote refs back; exit status alone is not synchronization.
            observed = remote_heads(archive, config.git_url, **connection)
        except (PushError, ArchiveError, OSError, subprocess.SubprocessError) as problem:
            error = str(problem) if isinstance(problem, PushError) else 'The local archive could not be prepared for synchronization. The service will retry.'
        now = timezone.now()
        if not heads:
            try:
                heads = branch_heads(archive.records())
            except (ArchiveError, OSError):
                heads = {}
        statuses = {}
        for name, record in heads.items():
            remote = observed.get('refs/heads/' + name)
            matched = not error and remote == record['git_commit'] and observed.get(BACKUP_REF) == metadata
            statuses[name] = {'state': 'synchronized' if matched else 'failed',
                              'local_commit': record['git_commit'], 'remote_commit': remote,
                              'message': '' if matched else (error or 'Remote verification did not match the saved branch. The service will retry.')}
        backed_up = not error and (observed.get(DISCUSSION_REF) == discussion_sha)
        query.update(branches=statuses, checked_at=now, discussion_backup={
            'state': 'synchronized' if backed_up else 'failed', 'revision': discussion_revision,
            'message': '' if backed_up else (error or 'Comment backup verification failed. The service will retry.'),
            'remote_commit': observed.get(DISCUSSION_REF)})
        # A save arriving during the push keeps its immediate queue entry.
        query.filter(requested_sequence=requested, requested_discussion_revision=requested_discussion).update(
            next_attempt_at=now + timedelta(seconds=settings.UPSTREAM_SYNC_INTERVAL))
        return True


def run_due(force=False):
    query = PaperUpstream.objects.filter(removed_at=None).exclude(git_url='')
    if not force:
        query = query.filter(next_attempt_at__lte=timezone.now())
    count = 0
    for paper_id in query.order_by('next_attempt_at').values_list('paper_id', flat=True):
        try:
            count += bool(sync_paper(paper_id))
        except Exception:
            # A broken paper must not terminate retries for every other paper.
            logger.exception('Upstream worker failed for paper %s', paper_id)
    return count
