"""Append-only official records. The database and private Git objects are indexes.

A single-host file lock serializes each paper's writers. Atomic hard-link
publication exposes only fsynced complete records. No existing record is replaced.
An accepted record contains the snapshot and branch event in one durability unit.
"""
import base64
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from contextlib import contextmanager
from uuid import UUID, uuid4
from django.conf import settings


class ArchiveError(Exception):
    status = 400


class Conflict(ArchiveError):
    status = 409


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def uid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise ArchiveError('Invalid record identifier')


def text_value(value, limit=10000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ArchiveError(f'Text must contain 1–{limit} characters')
    return value.strip()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def branch_name(value, internal=False):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,79}', value) or any(p in ('', '.', '..') for p in value.split('/')):
        raise ArchiveError('Use a branch name of 1–80 letters, numbers, dots, dashes or slashes')
    if value.startswith('review/') and not internal:
        raise ArchiveError('Review branches are managed through merge proposals')
    if (value == 'papertrail' or value.startswith('papertrail/')) and not internal:
        raise ArchiveError('The papertrail namespace is reserved for the complete upstream archive')
    return value


def parents_of(record):
    return record.get('parents', [record['parent']] if record['parent'] else [])


def branch_heads(records):
    return {r['branch']: r for r in records}


def ancestors(records, commit_id):
    by_id = {r['id']: r for r in records}
    found, pending = set(), [commit_id]
    while pending:
        current = pending.pop()
        if current not in by_id:
            raise ArchiveError('Commit does not belong to this paper')
        if current not in found:
            found.add(current)
            pending.extend(parents_of(by_id[current]))
    return found


def immutable_write(path, data):
    created = []
    parent = path.parent
    while not parent.exists():
        created.append(parent)
        parent = parent.parent
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise ArchiveError('Symlinks are not permitted in the archive')
    fd, temporary = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o400)
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise Conflict('Immutable identifier already contains different bytes')
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        # Persist newly created ancestor directory entries before acknowledging.
        for directory in created:
            descriptor = os.open(directory.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    finally:
        os.unlink(temporary)


class Archive:
    def __init__(self, paper_id, root=None, private=None):
        self.paper_id = uid(paper_id)
        self.root = Path(root if root is not None else settings.ARCHIVE_ROOT)
        self.path = self.root / 'papers' / self.paper_id
        self.private = Path(private if private is not None else settings.PRIVATE_ROOT)
        self.database_discussions = False  # Enabled by the live service; legacy recovery stays byte-exact.
        for path in (self.root, self.root / 'papers', self.path, self.path / 'commits', self.path / 'artifacts'):
            if path.is_symlink():
                raise ArchiveError('Symlinks are not permitted in the archive')

    @contextmanager
    def lock(self):
        self.private.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.private / f'{self.paper_id}.lock', 'a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def records(self):
        records = []
        known, heads = {}, {}
        for file in sorted((self.path / 'commits').glob('*.json')):
            if file.is_symlink():
                raise ArchiveError('Symlink in history')
            try:
                record = json.loads(file.read_bytes())
                digest = record['id']
                payload = {k: v for k, v in record.items() if k != 'id'}
                if fingerprint(canonical(payload)) != digest:
                    raise ValueError('checksum')
                if record['sequence'] != len(records) + 1 or record['paper_id'] != self.paper_id:
                    raise ValueError('sequence')
                if file.name != f'{record["sequence"]:012d}-{digest}.json':
                    raise ValueError('filename')
                if record['schema'] == 1:
                    if record['branch'] != 'master' or any(r['schema'] != 1 for r in records):
                        raise ValueError('legacy schema/branch')
                    if record['parent'] != (records[-1]['id'] if records else None):
                        raise ValueError('legacy parent')
                elif record['schema'] == 2:
                    name = branch_name(record['branch'], internal=True)
                    parents = record['parents']
                    if not isinstance(parents, list) or len(parents) > 3 or len(set(parents)) != len(parents) or any(p not in known for p in parents):
                        raise ValueError('parents')
                    if record['parent'] != (parents[0] if parents else None):
                        raise ValueError('primary parent')
                    if name in heads:
                        if record['branch_event'] != 'advance' or not parents or parents[0] != heads[name]:
                            raise ValueError('branch advancement')
                    elif record['branch_event'] != 'create' or (records and not parents) or (not records and name != 'master'):
                        raise ValueError('branch creation')
                else:
                    raise ValueError('schema')
                for artifact in record['state']['artifacts'].values():
                    self.artifact(artifact['sha256'], artifact['size'])
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
                raise ArchiveError(f'Archive validation failed: {file.name}') from error
            records.append(record)
            known[digest] = record
            heads[record['branch']] = digest
        return records

    @classmethod
    def restore_bundle(cls, bundle, dry_run=False):
        """Offline administrator recovery; never trusts paths supplied by an export.

        Existing histories accept exact repeat imports only. No merge, privilege
        import, author impersonation, or extension of an existing history.
        """
        import shutil
        if not isinstance(bundle, dict) or bundle.get('schema') != 1:
            raise ArchiveError('Unsupported export schema')
        archive = cls(bundle.get('paper_id'))
        records = bundle.get('records')
        blobs = bundle.get('artifacts')
        if not isinstance(records, list) or not records or not isinstance(blobs, dict):
            raise ArchiveError('Incomplete export')
        archive.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix='.restore-', dir=archive.root) as temp:
            staging = cls(archive.paper_id, root=Path(temp) / 'common', private=Path(temp) / 'private')
            for digest, encoded in blobs.items():
                if not re.fullmatch('[a-f0-9]{64}', digest):
                    raise ArchiveError('Invalid artifact key')
                try:
                    data = base64.b64decode(encoded, validate=True)
                except (ValueError, TypeError) as error:
                    raise ArchiveError('Invalid artifact encoding') from error
                if len(data) > 12 * 1024 * 1024 or fingerprint(data) != digest:
                    raise ArchiveError('Artifact checksum or size mismatch')
                immutable_write(staging.path / 'artifacts' / digest, data)
            for sequence, record in enumerate(records, 1):
                if not isinstance(record, dict):
                    raise ArchiveError('Invalid commit record')
                digest = record.get('id', '')
                if not re.fullmatch('[a-f0-9]{64}', digest):
                    raise ArchiveError('Invalid commit identifier')
                immutable_write(staging.path / 'commits' / f'{sequence:012d}-{digest}.json', canonical(record))
            validated = staging.records()
            staging.rebuild_git(validated)
            if dry_run:
                return branch_heads(validated)['master']
            with archive.lock():
                if archive.path.exists():
                    if archive.export_unlocked() != bundle:
                        raise Conflict('Existing paper differs; recovery cannot overwrite it')
                    return archive.head()
                archive.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.rename(staging.path, archive.path)
                directory = os.open(archive.path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
                shutil.move(str(staging.private / f'{archive.paper_id}.git'), str(archive.private / f'{archive.paper_id}.git'))
            return branch_heads(validated)['master']

    def head(self, branch='master', records=None):
        branch_name(branch, internal=True)
        record = branch_heads(self.records() if records is None else records).get(branch)
        if record is None:
            raise ArchiveError('Branch has no accepted history')
        return record

    def artifact(self, digest, size=None):
        if not re.fullmatch('[a-f0-9]{64}', str(digest)):
            raise ArchiveError('Invalid artifact fingerprint')
        path = self.path / 'artifacts' / digest
        if path.is_symlink() or not path.is_file():
            raise ArchiveError('Missing or unsafe artifact')
        data = path.read_bytes()
        if fingerprint(data) != digest or (size is not None and size != len(data)):
            raise ArchiveError('Artifact checksum/size mismatch')
        return data

    def git_commit(self, state, author, when, message, parent_git):
        self.private.mkdir(parents=True, exist_ok=True, mode=0o700)
        repo = self.private / f'{self.paper_id}.git'
        env = {**os.environ, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_AUTHOR_NAME': author['label'], 'GIT_AUTHOR_EMAIL': 'actor@paper.invalid', 'GIT_COMMITTER_NAME': 'Paper Platform', 'GIT_COMMITTER_EMAIL': 'publisher@paper.invalid', 'GIT_AUTHOR_DATE': when, 'GIT_COMMITTER_DATE': when}
        def git(*args, data=None):
            return subprocess.run(['git', '--git-dir', str(repo), *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, env=env).stdout.decode().strip()
        if not repo.exists():
            subprocess.run(['git', 'init', '--bare', str(repo)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        blob = git('hash-object', '-w', '--stdin', data=canonical(state))
        entries = f'100644 blob {blob}\tworkspace.json\n'
        source = (state.get('manuscript') or {}).get('source')
        if source and source.get('format') == 'markdown':
            manuscript = ('# ' + source['title'] + '\n\n' + source['body'] + '\n').encode()
            source_blob = git('hash-object', '-w', '--stdin', data=manuscript)
            entries += f'100644 blob {source_blob}\tmanuscript.md\n'
        elif source and source.get('format') == 'latex':
            from .latex import manuscript_tex
            source_blob = git('hash-object', '-w', '--stdin', data=manuscript_tex(source))
            entries += f'100644 blob {source_blob}\tmanuscript.tex\n'
        tree = git('mktree', data=entries.encode())
        args = ['commit-tree', tree]
        for parent in parent_git if isinstance(parent_git, list) else ([parent_git] if parent_git else []):
            args.extend(['-p', parent])
        return git(*args, data=(message + '\n').encode())

    def rebuild_git(self, records=None):
        known = {}
        for record in records if records is not None else self.records():
            actual = self.git_commit(record['state'], record['actor'], record['created_at'], record['note'], [known[p] for p in parents_of(record)])
            if actual != record['git_commit']:
                raise ArchiveError('Git reconstruction does not match retained history')
            known[record['id']] = actual

    def retry(self, records, request_id, actor, note, command, branch):
        request_id = uid(request_id)
        note = text_value(note, 1000)
        payload = {'actor': actor['id'], 'command': command, 'note': note}
        digest = fingerprint(canonical({**payload, 'branch': branch}))
        for old in records:
            if old['request_id'] == request_id:
                legacy = old['schema'] == 1 and branch == 'master' and old['request_hash'] == fingerprint(canonical(payload))
                if old['request_hash'] != digest and not legacy:
                    raise Conflict('Request identifier reused for a different operation')
                return old
        return None

    def append(self, records, branch, parents, state, actor, note, request_id, command, **metadata):
        """Internal publication primitive; caller holds the paper lock."""
        if self.database_discussions:
            state = copy.deepcopy(state)
            state['threads'] = {}
            metadata['discussion_storage'] = 'database'
            if metadata.get('proposal'):
                metadata['proposal'] = {**metadata['proposal'], 'discussion': []}
        heads = branch_heads(records)
        if branch not in heads:
            if branch == 'review':
                raise ArchiveError('The review namespace is reserved for merge proposals. Choose another branch name.')
            if subprocess.run(['git', 'check-ref-format', 'refs/heads/' + branch], capture_output=True).returncode:
                raise ArchiveError('This branch name is not valid in Git. Choose a different name.')
            if any(name.startswith(branch + '/') or branch.startswith(name + '/') for name in heads):
                raise ArchiveError('This branch name conflicts with an existing Git branch path. Choose a different name.')
        from .branch_policy import is_discussion_change, require_working_creator
        if not is_discussion_change(command):
            require_working_creator(records, branch, actor)
        note = text_value(note, 1000)
        request_id = uid(request_id)
        for artifact in state['artifacts'].values():
            self.artifact(artifact['sha256'], artifact['size'])
        if records and not (self.private / f'{self.paper_id}.git').exists():
            self.rebuild_git(records)
        by_id = {r['id']: r for r in records}
        when = timestamp()
        git_id = self.git_commit(state, actor, when, note, [by_id[p]['git_commit'] for p in parents])
        record = {'schema': 2, 'paper_id': self.paper_id, 'branch': branch, 'branch_event': 'advance' if branch in branch_heads(records) else 'create', 'sequence': len(records) + 1, 'parent': parents[0] if parents else None, 'parents': parents, 'git_commit': git_id, 'created_at': when, 'actor': actor, 'note': text_value(note, 1000), 'request_id': uid(request_id), 'request_hash': fingerprint(canonical({'actor': actor['id'], 'command': command, 'note': note, 'branch': branch})), 'operation': command.get('type'), 'state': state, **metadata}
        if 'request_scope' in metadata:
            record['request_hash'] = fingerprint(canonical({'actor': actor['id'], 'command': command, 'note': note, 'branch': metadata['request_scope']}))
        record['id'] = fingerprint(canonical(record))
        immutable_write(self.path / 'commits' / f'{record["sequence"]:012d}-{record["id"]}.json', canonical(record))
        return record

    def publish(self, expected, request_id, actor, note, command, initial=None, branch='master', resolve_comment_recipient=None):
        branch = branch_name(branch)
        with self.lock():
            records = self.records()
            old = self.retry(records, request_id, actor, note, command, branch)
            if old:
                return old
            parent = branch_heads(records).get(branch)
            review_needed = False
            latest = parent
            if parent is None and records:
                raise ArchiveError('Create the branch before publishing changes')
            if parent:
                from .branch_policy import is_discussion_change, require_working_creator, require_compatible_head
                if not is_discussion_change(command):
                    require_working_creator(records, branch, actor)
                if not self.database_discussions and command.get('type') in ('resolve', 'delete') and parent['id'] != expected:
                    raise Conflict('The paper changed. Refresh and review your draft before retrying.')
                from .conflicts import submission_base
                parent, review_needed = submission_base(self, records, parent, expected, actor, note, request_id, command)
            elif expected is not None:
                raise Conflict('The paper changed. Refresh and review your draft before retrying.')
            state = copy.deepcopy(parent['state'] if parent else initial)
            if state is None:
                raise ArchiveError('Paper does not exist')
            if parent:
                from .sections import experiment_numbers
                numbers = experiment_numbers(records) if command.get('type') == 'experiment' else {}
                item_id = uid(command['id']) if command.get('type') == 'experiment' and command.get('id') else None
                number = numbers.get(item_id, max(numbers.values(), default=0) + 1)
                recipient = None
                if command.get('type') == 'comment':
                    from .comments import general_recipient
                    # Resolve only after the retry check, retaining the original request hash.
                    # A retry must still find the accepted commit after account names change.
                    recipient = (resolve_comment_recipient or general_recipient)(command.get('recipient'))
                from .sections import prepare_section_command
                apply_change(state, prepare_section_command(state, command, parent['id']), actor, number, recipient)
            if review_needed:
                from .conflicts import retain
                retain(self, records, latest, parent, state, actor, note, request_id, command)
            return self.append(records, branch, [parent['id']] if parent else [], state, actor, note, request_id, command)

    def fork(self, name, base_commit, from_branch, expected, actor, note, request_id):
        name, from_branch = branch_name(name), branch_name(from_branch)
        command = {'type': 'fork', 'base_commit': base_commit, 'from_branch': from_branch, 'source_head': expected}
        with self.lock():
            records = self.records()
            old = self.retry(records, request_id, actor, note, command, name)
            if old:
                return old
            if name in branch_heads(records):
                raise Conflict('Branch name already exists')
            source = self.head(from_branch, records)
            if expected != source['id']:
                raise Conflict('The source branch changed. Refresh before creating the branch.')
            if base_commit not in ancestors(records, source['id']):
                raise ArchiveError('Base commit is not in the selected branch history')
            base = next(r for r in records if r['id'] == base_commit)
            if base['branch'].startswith('review/'):
                raise ArchiveError('Choose an official commit rather than a merge review draft')
            return self.append(records, name, [base_commit], copy.deepcopy(base['state']), actor, note, request_id, command, fork={'base_commit': base_commit, 'from_branch': from_branch, 'source_head': expected})

    def export(self):
        with self.lock():
            return self.export_unlocked()

    def export_unlocked(self):
        records = self.records()
        hashes = {a['sha256'] for r in records for a in r['state']['artifacts'].values()}
        return {'schema': 1, 'paper_id': self.paper_id, 'records': records, 'artifacts': {h: base64.b64encode(self.artifact(h)).decode() for h in sorted(hashes)}}


def initial_state(title, description='', synthetic=False):
    return {'title': text_value(title, 240), 'description': description[:3000], 'synthetic': synthetic, 'manuscript': None, 'artifacts': {}, 'experiments': {}, 'threads': {}, 'tasks': {}, 'references': {}, 'tabs': {}}


def apply_change(state, command, actor, experiment_number=1, comment_recipient=None):
    kind = command.get('type')
    if kind == 'metadata':
        state['title'] = text_value(command.get('title'), 240)
        state['description'] = str(command.get('description', state['description']))[:3000]
    elif kind in ('tab', 'tab_order', 'tab_remove', 'tab_experiments'):
        from .sections import apply_tab
        apply_tab(state, command, actor)
    elif kind == 'comment':
        from .comments import general_recipient, validate_recipient_snapshot
        recipient = comment_recipient if comment_recipient is not None else general_recipient(command.get('recipient'))
        validate_recipient_snapshot(recipient)
        body = text_value(command.get('body'))
        thread_id = command.get('thread_id')
        if thread_id:
            thread = state['threads'].get(uid(thread_id))
            if not thread or thread.get('deleted'):
                raise ArchiveError('Discussion does not exist')
        else:
            target = command.get('target', {'kind': 'paper', 'id': 'paper'})
            if not isinstance(target, dict):
                raise ArchiveError('Invalid discussion target')
            target_kind = target.get('kind')
            if target_kind == 'paper':
                target = {'kind': 'paper', 'id': 'paper', 'paper_version': state['manuscript']['sha256'] if state['manuscript'] else None}
            elif target_kind == 'tab':
                from .sections import tab_target
                target = {'kind': 'tab', 'id': tab_target(state, target.get('id'))}
            elif target_kind in ('experiment', 'task'):
                collection = state['experiments' if target_kind == 'experiment' else 'tasks']
                item = collection.get(uid(target.get('id')))
                if not item or item.get('deleted'):
                    raise ArchiveError('Discussion target does not exist')
                target = {'kind': target_kind, 'id': item['id']}
            else:
                raise ArchiveError('Unsupported discussion target')
            thread_id = str(uuid4())
            thread = {'id': thread_id, 'target': target, 'resolved': False, 'comments': []}
            state['threads'][thread_id] = thread
        thread['comments'].append({'id': str(uuid4()), 'body': body, 'actor': actor, 'recipient': copy.deepcopy(recipient), 'created_at': timestamp()})
    elif kind == 'resolve':
        thread = state['threads'].get(uid(command.get('id')))
        if not thread or thread.get('deleted') or not isinstance(command.get('resolved'), bool):
            raise ArchiveError('Invalid discussion resolution')
        thread['resolved'] = command['resolved']
        thread['resolution'] = {'value': command['resolved'], 'actor': actor, 'at': timestamp()}
    elif kind == 'task':
        item_id = uid(command['id']) if command.get('id') else str(uuid4())
        status = command.get('status', 'open')
        if status not in ('open', 'in_progress', 'done'):
            raise ArchiveError('Invalid task status')
        if command.get('id') and item_id not in state['tasks']:
            raise ArchiveError('Task does not exist')
        state['tasks'][item_id] = {'id': item_id, 'title': text_value(command.get('title'), 240), 'status': status, 'owner': str(command.get('owner', 'Unassigned'))[:100], 'actor': actor}
    elif kind == 'experiment':
        from .sections import apply_experiment
        apply_experiment(state, command, actor, experiment_number)
    elif kind == 'manuscript':
        artifact = command['artifact']
        state['artifacts'][artifact['sha256']] = artifact
        state['manuscript'] = artifact
    elif kind == 'delete':
        from .auth import root_authorized
        if not root_authorized(actor):
            raise ArchiveError('Only the application root account may delete records')
        collection = {'comment': 'threads', 'experiment': 'experiments'}.get(command.get('kind'))
        if not collection:
            raise ArchiveError('Unsupported deletion target')
        item = state[collection].get(uid(command.get('id')))
        if not item:
            raise ArchiveError('Record does not exist')
        item['deleted'] = {'reason': text_value(command.get('reason'), 1000), 'actor': actor, 'at': timestamp()}
    else:
        raise ArchiveError('Unsupported change type')
