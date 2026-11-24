"""Repository-specific SSH identities; API responses contain public data only."""
import base64
import fcntl
import hashlib
import os
from pathlib import Path
import shlex
import stat
import subprocess
import tempfile
from uuid import uuid4

from django.conf import settings
from django.utils import timezone

from .archive import ArchiveError, uid
from .models import RepositorySSHKey


def public_metadata(key):
    return {'id': str(key.id), 'git_url': key.git_url, 'public_key': key.public_key,
            'fingerprint': key.fingerprint, 'created_at': key.created_at,
            'last_test_at': key.last_test_at, 'last_test_ok': key.last_test_ok,
            'last_test_message': key.last_test_message}


def key_directory():
    private = Path(settings.PRIVATE_ROOT)
    directory = private / 'ssh_keys'
    if private.is_symlink() or directory.is_symlink():
        raise ArchiveError('The SSH key storage directory is unsafe.')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    return directory


def identity_path(key):
    directory = key_directory() / str(key.id)
    identity = directory / 'identity'
    try:
        folder_mode, file_mode = directory.lstat(), identity.lstat()
        if (not stat.S_ISDIR(folder_mode.st_mode) or not stat.S_ISREG(file_mode.st_mode)
                or folder_mode.st_mode & 0o077 or file_mode.st_mode & 0o077
                or file_mode.st_uid != os.geteuid()):
            raise ArchiveError('The SSH private key must be accessible only to the service account.')
    except OSError as error:
        raise ArchiveError('The managed SSH private key is missing or unavailable. Restore the service key backup.') from error
    return identity


def generate_key(url):
    from .papers import ssh_url
    url = ssh_url(url)
    # The URL binding makes retries and reopening the form reuse the same key.
    directory = key_directory()
    with (directory / '.lock').open('a') as stream:
        os.chmod(stream.name, 0o600)
        fcntl.flock(stream, fcntl.LOCK_EX)
        existing = RepositorySSHKey.objects.filter(git_url=url).first()
        if existing:
            identity_path(existing)
            return existing
        key_id = uuid4()
        with tempfile.TemporaryDirectory(prefix='.generate-', dir=directory) as staging:
            identity = Path(staging) / 'identity'
            try:
                subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', f'papertrail:{key_id}', '-f', str(identity)],
                               check=True, capture_output=True, timeout=15)
                identity.chmod(0o600)
                public = identity.with_suffix('.pub').read_text().strip()
                kind, encoded, _ = public.split(' ', 2)
                if kind != 'ssh-ed25519':
                    raise ValueError('Unexpected key format')
                digest = base64.b64encode(hashlib.sha256(base64.b64decode(encoded, validate=True)).digest()).decode().rstrip('=')
                for path in (identity, identity.with_suffix('.pub')):
                    with path.open('rb') as file:
                        os.fsync(file.fileno())
                destination = directory / str(key_id)
                # Publish the complete key directory before its DB association.
                os.rename(staging, destination)
                fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                return RepositorySSHKey.objects.create(id=key_id, git_url=url, public_key=public, fingerprint='SHA256:' + digest)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise ArchiveError('Could not generate a repository SSH key. Check that ssh-keygen and private service storage are available.') from error


def select_key(key_id, url):
    if key_id is None or key_id == '':
        return None
    key = RepositorySSHKey.objects.filter(id=uid(key_id), git_url=url).first()
    if not key:
        raise ArchiveError('Select the SSH key generated for this repository URL.')
    identity_path(key)
    return key


def ssh_environment(key):
    command = ['ssh', '-F', '/dev/null', '-i', str(identity_path(key)),
               '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
               '-o', 'StrictHostKeyChecking=yes', '-o', 'IdentitiesOnly=yes',
               '-o', 'IdentityAgent=none', '-o', 'PasswordAuthentication=no',
               '-o', 'KbdInteractiveAuthentication=no']
    if settings.SSH_KNOWN_HOSTS_FILE:
        path = str(settings.SSH_KNOWN_HOSTS_FILE).replace('\\', '\\\\').replace('"', '\\"')
        command += ['-o', f'UserKnownHostsFile="{path}"']
    return {'GIT_SSH_COMMAND': shlex.join(command), 'GIT_SSH_VARIANT': 'ssh',
            'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}


def test_connection(url, key_id=None):
    from .papers import ssh_url
    from .upstream import PushError, repository_command
    url = ssh_url(url)
    key = select_key(key_id, url)
    try:
        repository_command(None, 'ls-remote', '--', url, ssh_key=key)
        result = {'ok': True, 'message': 'Read access verified. Write permission will be checked by the first push.'}
    except PushError as error:
        result = {'ok': False, 'message': str(error)}
    checked_at = timezone.now()
    if key:
        RepositorySSHKey.objects.filter(pk=key.pk).update(last_test_at=checked_at,
            last_test_ok=result['ok'], last_test_message=result['message'])
    return {**result, 'checked_at': checked_at}
