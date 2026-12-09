"""User-owned installation directories and durable, narrowly scoped recovery.

This module also runs under the system Python 3.9 used for initial bootstrap.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import socket
import stat
import subprocess
import tempfile
import uuid
from contextlib import contextmanager

from .release import DeploymentError


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, indent=2)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
        with directory_fd(path.parent) as directory:
            os.fsync(directory)
    finally:
        if os.path.exists(name): os.unlink(name)


@contextmanager
def directory_fd(path):
    fd = os.open(path, os.O_DIRECTORY)
    try: yield fd
    finally: os.close(fd)


def read_json(path):
    return json.loads(Path(path).read_text()) if Path(path).exists() else None


@contextmanager
def operation_lock(path):
    """Never follow a lock symlink or permit parallel operations on the same files."""
    path=Path(path)
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode & 0o077 or info.st_nlink!=1:
            raise DeploymentError('Unsafe installation lock file: '+str(path))
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise DeploymentError('Another operation owns this installation. Wait for it to finish.') from None
        yield fd
    finally:os.close(fd)


def checked_path(value):
    path = Path(value).expanduser()
    if not path.is_absolute() or any(ord(c) < 32 or ord(c) == 127 for c in str(path)):
        raise DeploymentError('Use an absolute installation directory without control characters.')
    if path.is_symlink():
        raise DeploymentError('The installation directory itself must not be a symbolic link.')
    path = path.resolve()
    if path == Path('/') or path == Path.home().resolve():
        raise DeploymentError('Choose a dedicated subdirectory, not / or your entire home directory.')
    return path


def mount_info(path):
    result = subprocess.run(['findmnt', '--json', '--target', str(path), '--output', 'TARGET,SOURCE,FSTYPE,OPTIONS'],
                            text=True, capture_output=True)
    if result.returncode:
        raise DeploymentError('Cannot identify the installation filesystem: '+result.stderr.strip())
    entries = json.loads(result.stdout).get('filesystems', [])
    if len(entries) != 1: raise DeploymentError('Cannot identify a unique installation mount.')
    return entries[0]


def validate_mount(value, mode=None):
    options = set(value['options'].split(','))
    if 'ro' in options or 'noexec' in options:
        raise DeploymentError('The installation mount must allow writing and executing private runtimes.')
    if value['fstype'].startswith('nfs'):
        if 'hard' not in options or options.intersection({'soft', 'softerr', 'softreval'}):
            raise DeploymentError('NFS installation requires a hard mount; soft mounts are unsafe for PostgreSQL.')
        if mode == 'local':
            raise DeploymentError('New NFS installations require --mode https with PostgreSQL; local SQLite storage needs a local filesystem.')


class Layout:
    def __init__(self, root):
        self.root = checked_path(root)
        self.marker = self.root/'.papertrail.json'
        self.control = self.root/'control'
        self.tools = self.root/'tools'
        self.cache = self.root/'cache'
        self.temp = self.root/'tmp'
        self.downloads = self.cache/'downloads'
        self.releases = self.root/'releases'
        self.runtime = self.root/'data'
        self.database = self.root/'database'
        self.config = self.root/'config'
        self.logs = self.root/'logs'
        self.backups = self.root/'backups'
        self.installation = self.control/'installation.json'
        self.operation = self.control/'operation.json'
        self.name = 'papertrail-'+hashlib.sha256(str(self.root).encode()).hexdigest()[:12]
        self.socket = Path('/run')/self.name
        self.lock_fds=()

    def reserve(self,reservation_id=None):
        if os.geteuid() == 0:
            raise DeploymentError('Install as a regular OS user. Only service registration uses sudo.')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        info=self.root.stat()
        if info.st_uid!=os.geteuid() or info.st_mode & 0o022:
            raise DeploymentError('Installation directory must be owned by your account and not writable by other users/groups.')
        with operation_lock(self.root/'.reserve.lock'):
            return self._reserve_locked(reservation_id)

    def _reserve_locked(self,reservation_id=None):
        token=reservation_id or uuid.uuid4().hex
        if len(token)!=32 or any(c not in '0123456789abcdef' for c in token):
            raise DeploymentError('Invalid destination reservation identifier.')
        provisional=self.root/('.reservation-'+token)
        if self.root.exists():
            info = self.root.stat()
            if not self.root.is_dir() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise DeploymentError('Installation directory must be owned by your account and not writable by other users/groups.')
            if not self.marker.exists() and any(p not in (provisional,self.root/'.reserve.lock') for p in self.root.iterdir()):
                raise DeploymentError('Destination is not an empty dedicated directory or a recognized Papertrail installation.')
        else:
            self.root.mkdir(parents=True, mode=0o700)
        if self.marker.exists():
            self.check()
        else:
            mount = mount_info(self.root); validate_mount(mount)
            record={'format':1, 'id':token, 'root':str(self.root),
                        'uid':os.geteuid(), 'user':pwd.getpwuid(os.geteuid()).pw_name, 'host':socket.getfqdn(),
                        'mount':{k:mount[k] for k in ('target','source','fstype')}}
            if provisional.is_symlink():raise DeploymentError('Unsafe reservation file.')
            with provisional.open('w') as stream:
                os.fchmod(stream.fileno(),0o600)
                json.dump(record,stream);stream.flush();os.fsync(stream.fileno())
            provisional.replace(self.marker)
            with directory_fd(self.root) as fd:os.fsync(fd)
        for path in (self.control,self.tools,self.cache,self.temp,self.downloads,self.releases,
                     self.runtime,self.config,self.logs,self.backups,self.control/'home',self.root/'proxy'):
            if path.is_symlink(): raise DeploymentError('Unsafe installation directory: '+str(path))
            path.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.probe()
        return self

    def check(self, mode=None, service_namespace=False):
        if not self.root.is_dir() or self.root.stat().st_uid != os.geteuid() or self.root.stat().st_mode & 0o022:
            raise DeploymentError('Installation directory ownership or permissions changed.')
        if not self.marker.is_file() or self.marker.is_symlink():
            raise DeploymentError('Installation marker is missing; the selected mount may be unavailable. Nothing will be initialized.')
        info = self.marker.stat()
        record = read_json(self.marker)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077 or record.get('format') != 1 or record.get('uid') != os.geteuid() or record.get('root') != str(self.root):
            raise DeploymentError('Installation owner/path/format does not match; refusing to adopt it.')
        if record.get('host') != socket.getfqdn():
            raise DeploymentError('This installation belongs to '+record.get('host','another host')+'. Stop and migrate it explicitly before using another host.')
        current = mount_info(self.root)
        # systemd binds the destination read-only into its service namespace.
        # The underlying filesystem/export must still match the recorded mount.
        service_bind=(service_namespace and current['target']==str(self.root)
                      and current['fstype']==record['mount']['fstype']
                      and current['source'].split('[')[0]==record['mount']['source'].split('[')[0])
        inspected=dict(current)
        if service_bind:
            inspected['options']=','.join(x for x in current['options'].split(',') if x!='ro')
        validate_mount(inspected,mode)
        if not service_bind and any(current[k] != record['mount'][k] for k in ('target','source','fstype')):
            raise DeploymentError('Installation mount changed or disappeared. Restore the recorded mount before retrying.')
        return record

    def probe(self):
        with tempfile.TemporaryDirectory(prefix='storage-check-',dir=self.temp) as directory:
            path = Path(directory)/'probe'
            with path.open('w') as stream:
                os.fchmod(stream.fileno(),0o600)
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                stream.write('papertrail');stream.flush();os.fsync(stream.fileno())
            path.rename(path.with_name('renamed'))
            if path.with_name('renamed').stat().st_mode & 0o077:
                raise DeploymentError('Filesystem does not preserve private file permissions.')

    def prepare_service_paths(self, compiler):
        """Approved traverse-only paths for HTTPS systemd namespace construction.

        Only these exact directories change; never recurse, follow a link, change
        ancestors outside this installation, or alter data/credential permissions.
        """
        self.check('https')
        compiler=Path(compiler)
        if compiler.parent!=self.tools or not compiler.name.startswith('latex-'):
            raise DeploymentError('Compiler service path must be a managed tool inside this installation.')
        paths=(self.root,self.tools,self.config,self.logs,self.temp,compiler)
        for path in paths:
            info=path.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode & 0o022:
                raise DeploymentError('Unsafe service directory; permissions were not changed: '+str(path))
        for path in paths:path.chmod(0o711)

    @contextmanager
    def lock(self):
        self.check()
        with operation_lock(self.control/'install.lock') as fd:
            self.lock_fds=(fd,)
            try:yield
            finally:self.lock_fds=()

    def environment(self):
        return dict(os.environ, TMPDIR=str(self.temp), TEMP=str(self.temp), TMP=str(self.temp),
                    HOME=str(self.control/'home'), XDG_CONFIG_HOME=str(self.control/'home/config'),
                    XDG_CACHE_HOME=str(self.cache), PIP_CACHE_DIR=str(self.cache/'pip'),
                    npm_config_cache=str(self.cache/'npm'), MAMBA_ROOT_PREFIX=str(self.cache/'mamba'),
                    CONDA_PKGS_DIRS=str(self.cache/'conda-pkgs'))

    def remove_partial(self, path):
        """Only exact journal-owned disposable trees; never delete a live release/data."""
        path = Path(path)
        record = read_json(self.control/'artifacts.json') or {}
        relative = path.relative_to(self.root).as_posix()
        if relative not in record or record[relative].get('complete'):
            raise DeploymentError('Refusing to remove an unowned or completed artifact: '+relative)
        if not any(path.parent == folder for folder in (self.tools,self.releases,self.temp)):
            raise DeploymentError('Only tool/release/temporary artifacts may be rebuilt.')
        if path.is_symlink(): raise DeploymentError('Refusing to clean a symlink artifact.')
        if path.exists(): shutil.rmtree(path)

    def artifact(self,path,complete=False):
        path=Path(path)
        if path.parent not in (self.tools,self.releases,self.temp):
            raise DeploymentError('Not a disposable artifact directory.')
        records=read_json(self.control/'artifacts.json') or {}
        key=path.relative_to(self.root).as_posix()
        if path.exists() and key not in records:
            raise DeploymentError('Unrecognized files at '+str(path)+'; nothing was deleted.')
        if records.get(key,{}).get('complete') and not complete:
            raise DeploymentError('Completed artifacts cannot be reset or automatically removed.')
        records[key]={'complete':complete}
        atomic_json(self.control/'artifacts.json',records)
