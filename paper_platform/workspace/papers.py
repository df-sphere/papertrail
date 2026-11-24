"""Root-only repository registration. Remote repositories never supply accounts."""
import base64
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import re
import subprocess
import tempfile

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .archive import Archive, ArchiveError, Conflict, branch_heads, canonical, fingerprint, initial_state, uid
from .models import Membership, PaperUpstream
from .upstream import BACKUP_REF, DISCUSSION_REF, PushError, configure, repository_command, validate_url


def read_discussions(repo, records):
    from .discussions import validate_export
    files, total = {}, 0
    for entry in repository_command(repo, 'ls-tree', '-r', '-l', '-z', DISCUSSION_REF).split(b'\0'):
        if not entry: continue
        metadata, path = entry.split(b'\t', 1)
        mode, kind, digest, size = metadata.split()
        path = path.decode('utf-8')
        total += int(size)
        if (mode != b'100644' or kind != b'blob' or path in files or int(size) > 12*1024*1024 or total > 512*1024*1024
                or (path != 'discussion.json' and not re.fullmatch(r'events/\d{12}-[a-f0-9-]{36}\.json', path))):
            raise ArchiveError('Invalid or oversized discussion backup.')
        files[path] = json.loads(repository_command(repo, 'cat-file', 'blob', digest.decode()))
    manifest = files.pop('discussion.json')
    if manifest != {'schema':1, 'paper_id':records[0]['paper_id']}:
        raise ArchiveError('Invalid discussion backup manifest.')
    values = []
    for path, value in sorted(files.items()):
        if path != f'events/{len(values)+1:012d}-{value["id"]}.json':
            raise ArchiveError('Invalid discussion event filename.')
        values.append(value)
    return validate_export({**manifest, 'events':values}, records)

INVALID_FORMAT = 'This repository is not a valid Papertrail repository. Choose an empty repository or update it to the Papertrail format and try again.'


@contextmanager
def registration_lock():
    private = Path(settings.PRIVATE_ROOT)
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (private / 'paper-registration.lock').open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def ssh_url(value):
    value = validate_url(value)
    if not value or value.startswith('https://'):
        raise ArchiveError('Provide an SSH Git URL, for example git@host:team/paper.git.')
    return value


def read_repository(repo):
    """Read regular Git blobs without checking out or executing repository files."""
    def git(*args):
        return repository_command(repo, *args)
    try:
        refs = dict(line.split(' ', 1) for line in git('for-each-ref', '--format=%(refname) %(objectname)').decode().splitlines())
    except (ValueError, PushError) as error:
        raise ArchiveError(INVALID_FORMAT) from error
    if not refs:
        return None
    if BACKUP_REF not in refs:
        raise ArchiveError(INVALID_FORMAT)
    try:
        entries = {}
        total = 0
        for entry in git('ls-tree', '-r', '-l', '-z', BACKUP_REF).split(b'\0'):
            if not entry:
                continue
            metadata, path = entry.split(b'\t', 1)
            mode, kind, digest, size = metadata.split()
            path = path.decode('utf-8')
            if mode != b'100644' or kind != b'blob' or path in entries:
                raise ValueError('Not a regular archive file')
            total += int(size)
            if int(size) > 12 * 1024 * 1024 or total > 512 * 1024 * 1024:
                raise ArchiveError('This repository exceeds the import limit (12 MB per file, 512 MB total).')
            if path != 'paper.json' and not re.fullmatch(r'(commits/\d{12}-[a-f0-9]{64}\.json|artifacts/[a-f0-9]{64})', path):
                raise ValueError('Unexpected archive path')
            entries[path] = git('cat-file', 'blob', digest.decode())
        manifest = json.loads(entries.pop('paper.json'))
        if manifest != {'schema': 1, 'paper_id': uid(manifest.get('paper_id'))}:
            raise ValueError('Manifest')
        records, blobs = [], {}
        for path, data in sorted(entries.items()):
            if path.startswith('commits/'):
                record = json.loads(data)
                if path != f'commits/{len(records) + 1:012d}-{record["id"]}.json':
                    raise ValueError('Record filename')
                records.append(record)
            else:
                blobs[path.split('/')[1]] = base64.b64encode(data).decode()
        bundle = {**manifest, 'records': records, 'artifacts': blobs}
        Archive.restore_bundle(bundle, dry_run=True)
        expected_blobs = {item['sha256'] for record in records for item in record['state']['artifacts'].values()}
        if set(blobs) != expected_blobs:
            raise ValueError('Archive artifacts differ from the retained records')
        heads = branch_heads(records)
        expected = {'refs/heads/' + name: record['git_commit'] for name, record in heads.items()}
        actual = {name: sha for name, sha in refs.items() if name.startswith('refs/heads/') and name not in (BACKUP_REF, DISCUSSION_REF)}
        if actual != expected or any(name == 'papertrail' or name.startswith('papertrail/') for name in heads):
            raise ValueError('Branches differ from the retained archive')
        # Every original Git commit must be present, not just its recorded hash.
        for record in records:
            if git('cat-file', '-t', record['git_commit']).strip() != b'commit':
                raise ValueError('Missing original commit')
        if DISCUSSION_REF in refs:
            bundle['discussions'] = read_discussions(repo, records)
        return bundle
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError, PushError, ArchiveError) as error:
        if isinstance(error, ArchiveError) and 'import limit' in str(error):
            raise
        raise ArchiveError(INVALID_FORMAT) from error


def add_paper(user, actor, data, request_key):
    key = uid(request_key)
    url = ssh_url(data.get('git_url'))
    from .ssh_keys import select_key
    ssh_key = select_key(data.get('ssh_key_id'), url)
    requested_id = uid(data.get('id'))
    signature = fingerprint(canonical({'id': requested_id, 'git_url': url,
                                       'title': data.get('title', ''), 'description': data.get('description', ''),
                                       **({'ssh_key_id': str(ssh_key.pk)} if ssh_key else {})}))
    with registration_lock():
        previous = PaperUpstream.objects.filter(registration_key=key).first()
        if previous:
            if previous.registration_hash != signature or previous.removed_at:
                raise Conflict('This add-paper request has already been used. Start a new request.')
            return Archive(previous.paper_id).head()
        if PaperUpstream.objects.filter(git_url=url, removed_at=None).exists():
            raise Conflict('This repository is already registered as a paper.')
        with tempfile.TemporaryDirectory(prefix='paper-clone-', dir=settings.PRIVATE_ROOT) as directory:
            repo = Path(directory) / 'repository.git'
            try:
                repository_command(None, 'clone', '--bare', '--', url, str(repo), timeout=120, ssh_key=ssh_key)
            except PushError as error:
                raise ArchiveError('Could not clone the repository over SSH. ' + str(error)) from error
            bundle = read_repository(repo)
            paper_id = bundle['paper_id'] if bundle else requested_id
            archive = Archive(paper_id)
            existing = PaperUpstream.objects.filter(paper_id=paper_id).first()
            if (existing and not existing.removed_at) or (not existing and Membership.objects.filter(paper_id=paper_id).exists()):
                raise Conflict('This Papertrail paper is already registered on this installation.')
            imported = existing.imported_branches if existing else (list(branch_heads(bundle['records'])) if bundle else [])
            if bundle:
                # Exact reimports are safe; different retained local history is
                # never replaced by an older or conflicting upstream snapshot.
                from .discussions import restore
                discussion_bundle = bundle.get('discussions')
                content_bundle = {k:v for k,v in bundle.items() if k != 'discussions'}
                if discussion_bundle and archive.path.exists():
                    restore(archive, discussion_bundle, dry_run=True)
                record = Archive.restore_bundle(content_bundle)
                if discussion_bundle:
                    restore(archive, discussion_bundle)
            else:
                state = initial_state(data.get('title') or 'Untitled paper', str(data.get('description', '')))
                record = archive.publish(None, key, actor, 'Created paper workspace', {'type': 'create', 'state': state}, initial=state)
            with transaction.atomic():
                Membership.objects.update_or_create(paper_id=paper_id, user=user, defaults={'role': 'owner'})
                configure(archive, url, ssh_key=ssh_key)
                PaperUpstream.objects.filter(paper_id=paper_id).update(
                    removed_at=None, imported_branches=imported, registration_key=key, registration_hash=signature)
            return record


def remove_paper(paper_id):
    archive = Archive(paper_id)
    with registration_lock():
        # Wait for an already-running push before completing removal. No later
        # periodic or queued push can start for the removed registration.
        with (archive.private / (archive.paper_id + '.sync.lock')).open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            with transaction.atomic():
                config, _ = PaperUpstream.objects.select_for_update().get_or_create(paper_id=paper_id)
                config.removed_at = timezone.now()
                config.generation += 1
                config.next_attempt_at = None
                config.save()
