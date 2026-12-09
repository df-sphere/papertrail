#!/usr/bin/env python3
"""Build releases as a user; manage Ubuntu, Debian or RHEL 9 as root."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import pwd
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import warnings
from urllib.request import Request, build_opener, ProxyHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy.release import DeploymentError, build_bundle, compatible, digest, inspect_bundle, validate_manifest, version
from deploy.templates import application_unit, caddyfile, proxy_unit, nginx_snippet
from deploy.network import network_settings, port_number, check_port, public_ports
from deploy.platforms import operating_system, supported_os, system_python, security_checks

APP = Path(__file__).resolve().parents[1]
PREFIX = Path('/opt/papertrail')
CONFIG = Path('/etc/papertrail')
DATA = Path('/var/lib/papertrail')
CACHE = Path('/var/cache/papertrail')
PROXY_DATA = Path('/var/lib/papertrail-proxy')
BACKUPS = Path('/var/backups/papertrail')
UNITS = Path('/etc/systemd/system')
WRAPPER = Path('/usr/local/bin/papertrail')
USER = 'papertrail'


def atomic_json(path, value, owner=None):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, name = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            if owner is not None:
                os.fchown(stream.fileno(), owner.pw_uid, owner.pw_gid)
            json.dump(value, stream, indent=2)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if os.path.exists(name): os.unlink(name)


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def run(args, *, input=None, stdout=None, stdin=None, check=True, env=None):
    # Commands contain paths and public configuration only, never passwords.
    environment = dict(os.environ if env is None else env)
    # Database administration and backups always target the local managed
    # database. An operator's PGHOST/PGPORT/service settings must not redirect it.
    for key in list(environment):
        if key.startswith('PG'):
            del environment[key]
    result = subprocess.run([str(arg) for arg in args], input=input, stdin=stdin,
                            stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE,
                            text=stdin is None and stdout is None, env=environment, cwd='/')
    if check and result.returncode:
        error = result.stderr.decode(errors='replace') if isinstance(result.stderr, bytes) else result.stderr
        raise DeploymentError(f'{Path(str(args[0])).name} failed: {error[-2000:]}')
    return result


def as_user(args, **kwargs):
    return run(['runuser', '-u', USER, '--', 'env', 'PYTHONDONTWRITEBYTECODE=1',
                f'PAPER_CONFIG_FILE={CONFIG / "config.json"}', f'HOME={DATA}', *args], **kwargs)


def manage(release, *args, **kwargs):
    return as_user([release / '.venv/bin/python', release / 'manage.py', *args], **kwargs)


def service(action, name='papertrail', check=True):
    return run(['systemctl', action, name + '.service'], check=check)


def running():
    return run(['systemctl', 'is-active', '--quiet', 'papertrail.service'], check=False).returncode == 0


def ready(domain, expected, public=False, port=8765):
    request = Request('https://' + domain + '/healthz/' if public else f'http://127.0.0.1:{port}/healthz/',
                      headers={} if public else {'Host': domain, 'X-Forwarded-Proto': 'https'})
    # Default TLS verification is mandatory; no insecure bypass.
    with build_opener(ProxyHandler({})).open(request, timeout=10) as response:
        value = json.load(response)
        if value != {'ready': True, 'version': expected}:
            raise DeploymentError('The service is not running the expected release.')


def wait_ready(domain, expected, port=8765):
    for _ in range(30):
        try:
            ready(domain, expected, port=port)
            return
        except Exception:
            time.sleep(1)
    raise DeploymentError('Readiness failed. Service remains stopped; inspect journalctl -u papertrail and resume the same upgrade or restore its backup.')


def password_prompt(label):
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            password = getpass.getpass(label)
            if password != getpass.getpass('Repeat root password: '):
                raise DeploymentError('Passwords did not match; the root password was not changed.')
            return password
        except (getpass.GetPassWarning, EOFError):
            raise DeploymentError('A private terminal is required for the root password prompt.') from None


def domain_name(value):
    if not isinstance(value, str) or len(value) > 253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*', value):
        raise DeploymentError('Use a lowercase DNS hostname without scheme, port, path or wildcards.')
    return value


def preflight(manifest, proxy='managed'):
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise DeploymentError('This package supports Linux x86_64. Other platforms need a separately tested compiler/package.')
    if not tuple(map(int, manifest['python']['min'].split('.'))) <= sys.version_info[:2] < tuple(map(int, manifest['python']['max_exclusive'].split('.'))):
        raise DeploymentError('Use Python 3.11–3.13 for this release.')
    if not supported_os(operating_system()):
        raise DeploymentError('The native installer supports Ubuntu 24.04, Debian 12/13 and RHEL 9. See DEPLOYMENT.md.')
    needed = ('python3', 'systemctl', 'runuser', 'useradd', 'psql', 'pg_dump', 'pg_restore',
              'createdb', 'dropdb', 'git', 'ssh', 'ssh-keygen', 'curl', 'tar', 'sha256sum', 'bwrap', 'prlimit')
    missing = [name for name in needed if not shutil.which(name)]
    if proxy == 'managed' and not Path('/usr/bin/caddy').is_file(): missing.append('/usr/bin/caddy')
    if missing:
        raise DeploymentError('Install prerequisites listed in DEPLOYMENT.md: ' + ', '.join(missing))
    major = int(postgres('psql', '-X', '-At', '-d', 'postgres', '-c', 'SHOW server_version_num').stdout.strip()) // 10000
    if not manifest['postgresql']['min'] <= major < manifest['postgresql']['max_exclusive']:
        raise DeploymentError('PostgreSQL major version is outside the release’s supported range; upgrade it separately first.')


def create_user(name, home):
    try:
        return pwd.getpwnam(name)
    except KeyError:
        run(['useradd', '--system', '--user-group', '--home-dir', home, '--no-create-home', '--shell', '/usr/sbin/nologin', name])
        return pwd.getpwnam(name)


def directory(path, owner=None, mode=0o700):
    if path.is_symlink(): raise DeploymentError(f'Unsafe directory: {path}')
    path.mkdir(parents=True, exist_ok=True, mode=mode)
    path.chmod(mode)
    if owner: os.chown(path, owner.pw_uid, owner.pw_gid)


def postgres(*args, **kwargs):
    return run(['runuser', '-u', 'postgres', '--', args[0], '--host=/var/run/postgresql',
                '--port=5432', '--username=postgres', *args[1:]], **kwargs)


def validate_managed_config(config):
    expected = {'PGDATABASE': 'papertrail', 'PGUSER': USER, 'PGHOST': '/var/run/postgresql',
                'PAPER_RUNTIME': str(DATA), 'PGPORT': '5432'}
    if any(config.get(key, '5432' if key == 'PGPORT' else None) != value for key, value in expected.items()):
        raise DeploymentError('Managed installations require their original runtime and local PostgreSQL database. Restore the installation configuration before upgrading or backing up.')


def provision_database():
    role = postgres('psql', '-X', '-At', '-v', 'ON_ERROR_STOP=1', '-d', 'postgres', '-c',
                    "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls FROM pg_roles WHERE rolname='papertrail'").stdout.strip()
    if role == 't': raise DeploymentError('The papertrail database role has excess privileges.')
    if not role:
        postgres('psql', '-X', '-v', 'ON_ERROR_STOP=1', '-d', 'postgres', '-c', 'CREATE ROLE papertrail LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION')
    exists = postgres('psql', '-X', '-At', '-d', 'postgres', '-c', "SELECT 1 FROM pg_database WHERE datname='papertrail'").stdout.strip()
    if not exists: postgres('createdb', '--owner=papertrail', 'papertrail')
    postgres('psql', '-X', '-v', 'ON_ERROR_STOP=1', '-d', 'postgres', '-c', 'REVOKE ALL ON DATABASE papertrail FROM PUBLIC')


def make_config(domain, owner, toolchain):
    path = CONFIG / 'config.json'
    if path.exists():
        config = read_json(path)
        validate_managed_config(config)
        if config['PAPER_HOSTS'] != domain:
            raise DeploymentError('This installation belongs to another hostname; refusing to replace its configuration.')
    else:
        config = {'PAPER_PRODUCTION': '1', 'PAPER_DEMO_LOGIN': '0', 'PAPER_SECRET_KEY': secrets.token_urlsafe(64),
                  'PAPER_HOSTS': domain, 'PAPER_RUNTIME': str(DATA), 'PAPER_PUBLIC_URL': 'https://' + domain,
                  'PAPER_SSH_KNOWN_HOSTS': str(CONFIG / 'known_hosts'),
                  'PGDATABASE': 'papertrail', 'PGUSER': USER, 'PGHOST': '/var/run/postgresql', 'PGPORT': '5432', 'PGSSLMODE': 'disable'}
    config['PAPER_LATEX_ROOT'] = str(toolchain)
    atomic_json(path, config, owner)
    return config


def prepare_release(bundle, manifest):
    directory(PREFIX / 'releases', mode=0o755)
    path = PREFIX / 'releases' / (manifest['version'] + '-' + manifest['release_id'][:12])
    if not path.exists():
        extracted = inspect_bundle(bundle, path)
        if extracted['release_id'] != manifest['release_id']:
            raise DeploymentError('The bundle changed while preparing the release.')
    else:
        for name, checksum in manifest['files'].items():
            if digest((path / name).read_bytes()) != checksum:
                raise DeploymentError('Existing release files changed. Refusing to reuse the release directory.')
    if (path / '.prepared').exists(): return path
    # Only the dependency environment is writable during setup. The service
    # must never be able to replace files later written by this root installer.
    directory(path / '.venv', pwd.getpwnam(USER), mode=0o755)
    as_user([system_python(), '-m', 'venv', path / '.venv'])
    as_user([path / '.venv/bin/python', '-m', 'pip', 'install', '--disable-pip-version-check', '-r', path / 'requirements.lock.txt'])
    # Code becomes read-only to the service account after dependency installation.
    run(['chown', '-R', 'root:root', path])
    run(['chmod', '-R', 'u=rwX,go=rX', path / '.venv'])
    shutil.copyfile(bundle, path / 'source.tar.gz')
    (path / 'source.tar.gz').chmod(0o600)
    (path / '.prepared').write_text(manifest['release_id'])
    return path


def prepare_latex(release):
    recipe = b''.join((release / name).read_bytes() for name in ('latex-setup.sh', 'latex-bootstrap.tex', 'latex-bootstrap-revtex.tex'))
    root = CACHE / ('latex-' + digest(recipe)[:16])
    marker = root / '.prepared'
    if not (marker.is_file() and not marker.is_symlink() and root.stat().st_uid == 0
            and marker.stat().st_uid == 0 and marker.read_text() == digest(recipe)):
        directory(root, pwd.getpwnam(USER))
        as_user(['env', f'PAPER_LATEX_ROOT={root}', 'bash', release / 'latex-setup.sh'])
        run(['chown', '-R', 'root:root', root])
        run(['chmod', '-R', 'u=rwX,go=rX', root])
        # The sandbox cache is immutable. Only its coordination lock is writable.
        lock = root / 'compile.lock'
        lock.unlink(missing_ok=True)
        with lock.open('x'):
            pass
        owner = pwd.getpwnam(USER)
        os.chown(lock, owner.pw_uid, owner.pw_gid)
        lock.chmod(0o600)
        marker.unlink(missing_ok=True)
        with marker.open('x') as stream:
            stream.write(digest(recipe))
    return root


def write_units(domain, network=None):
    network = network_settings(network)
    (UNITS / 'papertrail.service').write_text(application_unit(network['port']))
    (UNITS / 'papertrail.service').chmod(0o644)
    if network['proxy'] == 'managed':
        (UNITS / 'papertrail-proxy.service').write_text(proxy_unit())
        (UNITS / 'papertrail-proxy.service').chmod(0o644)
        (CONFIG / 'Caddyfile').write_text(caddyfile(domain, network['port']))
        (CONFIG / 'Caddyfile').chmod(0o644)
        run(['/usr/bin/caddy', 'validate', '--config', CONFIG / 'Caddyfile', '--adapter', 'caddyfile'])
    for name, contents in [('proxy-snippet.caddy', caddyfile(domain, network['port'], standalone=False)),
                           ('proxy-snippet.nginx', nginx_snippet(domain, network['port']))]:
        (CONFIG / name).write_text(contents)
        (CONFIG / name).chmod(0o644)
    wrapper = WRAPPER
    wrapper.write_text('#!/bin/sh\nexec /opt/papertrail/current/.venv/bin/python /opt/papertrail/current/deploy/manage.py "$@"\n')
    wrapper.chmod(0o755)
    run(['systemctl', 'daemon-reload'])


def activate_link(release):
    temporary = PREFIX / '.next'
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(release, target_is_directory=True)
    temporary.replace(PREFIX / 'current')


def verify_installed(installed):
    validate_managed_config(read_json(CONFIG / 'config.json') or {})
    expected = PREFIX / 'releases' / (installed['version'] + '-' + installed['release_id'][:12])
    if (PREFIX / 'current').resolve() != expected.resolve():
        raise DeploymentError('Active release does not match installation metadata. Inspect status and use supported recovery.')
    manifest = validate_manifest(read_json(expected / 'manifest.json'))
    if manifest['release_id'] != installed['release_id']:
        raise DeploymentError('Installed manifest changed.')
    for name, checksum in manifest['files'].items():
        if digest((expected / name).read_bytes()) != checksum:
            raise DeploymentError('Installed source was modified: ' + name)
    return expected


def state_for(manifest, domain, network=None):
    return {key: manifest[key] for key in ('format', 'storage_format', 'version', 'release_id')} | {
        'domain': domain, 'migrations': {name: checksum for name, checksum in manifest['files'].items()
            if name.startswith('workspace/migrations/') and name.endswith('.py')}, **network_settings(network)}


def stopped():
    result = service('stop', check=False)
    if result.returncode and running():
        raise DeploymentError('Could not stop the application. No backup or migration was attempted.')
    sys.path.insert(0, str(APP))
    from runtime_lock import check_available
    check_available(DATA)


def snapshot(installed, *, recovery=False):
    """Called only with all application writers stopped; DB and files form one state."""
    source = PREFIX / 'releases' / (installed['version'] + '-' + installed['release_id'][:12]) / 'source.tar.gz'
    if inspect_bundle(source)['release_id'] != installed['release_id']:
        raise DeploymentError('Saved application package does not match the installed release.')
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(3)
    temporary = BACKUPS / ('.pending-' + name)
    directory(temporary)
    try:
        with (temporary / 'database.dump').open('wb') as stream:
            as_user(['pg_dump', '--format=custom', '--no-owner', '--no-privileges', '--host=/var/run/postgresql', '--dbname=papertrail'], stdout=stream)
        with tarfile.open(temporary / 'runtime.tar.gz', 'w:gz') as archive:
            for path in sorted(DATA.rglob('*')):
                if path.is_symlink() or not (path.is_file() or path.is_dir()):
                    raise DeploymentError('Runtime backup contains an unsupported link or special file: ' + str(path.relative_to(DATA)))
                archive.add(path, arcname=path.relative_to(DATA).as_posix(), recursive=False)
        shutil.copyfile(CONFIG / 'config.json', temporary / 'config.json')
        shutil.copyfile(CONFIG / 'known_hosts', temporary / 'known_hosts')
        release = PREFIX / 'releases' / (installed['version'] + '-' + installed['release_id'][:12])
        shutil.copyfile(release / 'source.tar.gz', temporary / 'release.tar.gz')
        atomic_json(temporary / 'installation.json', installed)
        record = {'format': 1, 'id': name, 'version': installed['version'], 'recovery_only': recovery,
                  'files': {p.name: file_digest(p) for p in temporary.iterdir()}}
        atomic_json(temporary / 'backup.json', record)
        for path in temporary.iterdir(): path.chmod(0o600)
        destination = BACKUPS / name
        temporary.rename(destination)
        return destination
    except BaseException:
        # An incomplete snapshot is retained as .pending-* for diagnosis but can
        # never be selected as a completed recovery point.
        raise


def file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inspect_backup(path):
    path = Path(path)
    record = read_json(path / 'backup.json')
    expected = {'database.dump', 'runtime.tar.gz', 'config.json', 'known_hosts', 'release.tar.gz', 'installation.json'}
    if not record or record.get('format') != 1 or set(record.get('files', {})) != expected or record.get('recovery_only'):
        raise DeploymentError('Not a completed supported backup. Interrupted-state snapshots need manual recovery.')
    for name, checksum in record['files'].items():
        source = path / name
        if source.is_symlink() or not source.is_file(): raise DeploymentError('Backup files must be regular files.')
        with source.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != checksum:
                raise DeploymentError('Backup checksum failed: ' + name)
    installed = read_json(path / 'installation.json')
    manifest = inspect_bundle(path / 'release.tar.gz')
    if manifest['release_id'] != installed['release_id'] or manifest['version'] != installed['version']:
        raise DeploymentError('Backup code and installation metadata disagree.')
    return record, installed, manifest


def unpack_runtime(archive_path, destination):
    with tarfile.open(archive_path, 'r:gz') as archive:
        names = set()
        for item in archive.getmembers():
            parts = Path(item.name)
            if (parts.is_absolute() or '..' in parts.parts or '\\' in item.name
                    or item.name in names or not (item.isfile() or item.isdir())):
                raise DeploymentError('Unsafe runtime backup member.')
            names.add(item.name)
        destination.mkdir(mode=0o700)
        for item in archive.getmembers():
            target = destination / item.name
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if item.isdir(): target.mkdir(exist_ok=True, mode=0o700)
            else:
                with target.open('wb') as stream: shutil.copyfileobj(archive.extractfile(item), stream)
                target.chmod(item.mode & 0o700)


def install_or_upgrade(args):
    bundle = Path(args.bundle).resolve()
    manifest = inspect_bundle(bundle)
    installed = read_json(PREFIX / 'installation.json')
    action = compatible(manifest, installed)
    journal = read_json(PREFIX / 'operation.json')
    if journal and (journal.get('kind') != 'upgrade' or journal.get('release_id') != manifest['release_id']):
        raise DeploymentError('An interrupted operation exists. Resume its exact release or restore a completed backup.')
    if args.command == 'upgrade' and not installed:
        raise DeploymentError('No managed installation exists. Use install for a fresh server.')
    domain = domain_name(args.domain or (installed or journal or {}).get('domain', ''))
    if journal and journal['domain'] != domain:
        raise DeploymentError('Resume the interrupted operation using its original hostname.')
    if installed and installed['domain'] != domain:
        raise DeploymentError('An upgrade cannot change the deployment hostname.')
    network = network_settings(installed or journal)
    requested_port, requested_proxy = getattr(args, 'port', None), getattr(args, 'proxy', None)
    if requested_port is not None:
        if (installed or journal) and requested_port != network['port']:
            raise DeploymentError('The installed/interrupted port is preserved. Use set-port after completing installation.')
        network['port'] = port_number(requested_port)
    if requested_proxy is not None:
        if (installed or journal) and requested_proxy != network['proxy']:
            raise DeploymentError('The existing proxy mode is preserved; switching proxy ownership requires a separate migration.')
        network['proxy'] = requested_proxy
    if installed and not journal:
        verify_installed(installed)
    if action == 'unchanged' and not journal:
        print('This exact release is already installed. Accounts, configuration and data are unchanged.')
        return
    preflight(manifest, network['proxy'])
    if installed and not journal:
        manage((PREFIX / 'current').resolve(), 'check_installation')
    if not installed and not journal:
        reserved = postgres('psql', '-X', '-At', '-d', 'postgres', '-c',
            "SELECT 1 FROM pg_roles WHERE rolname='papertrail' UNION ALL SELECT 1 FROM pg_database WHERE datname='papertrail'").stdout.strip()
        if reserved:
            raise DeploymentError('Existing unmanaged PostgreSQL role/database named papertrail; refusing to adopt it.')
        for name in ((USER, 'papertrail-proxy') if network['proxy'] == 'managed' else (USER,)):
            try: pwd.getpwnam(name)
            except KeyError: pass
            else: raise DeploymentError(f'Existing system user {name}; refusing to adopt an unmanaged installation.')
        if DATA.exists() or (CONFIG / 'config.json').exists():
            raise DeploymentError('Existing unmanaged Papertrail data/configuration. Follow the documented migration procedure.')
        check_port(network['port'])
        if network['proxy'] == 'managed': public_ports()
    security_checks(network['port'], network['proxy'])
    if journal is None:
        journal = {'kind': 'upgrade', 'release_id': manifest['release_id'], 'version': manifest['version'],
                   'domain': domain, 'phase': 'preparing', 'backup': None, **network}
        atomic_json(PREFIX / 'operation.json', journal)
    owner = create_user(USER, DATA)
    proxy_owner = create_user('papertrail-proxy', PROXY_DATA) if network['proxy'] == 'managed' else None
    directory(CONFIG, mode=0o755)
    directory(DATA, owner)
    directory(CACHE, mode=0o755)
    if proxy_owner: directory(PROXY_DATA, proxy_owner)
    directory(BACKUPS)
    (CONFIG / 'known_hosts').touch(mode=0o644, exist_ok=True)
    (CONFIG / 'known_hosts').chmod(0o644)
    if not installed: provision_database()
    release = prepare_release(bundle, manifest)
    toolchain = prepare_latex(release)
    if installed:
        stopped()
        if not journal['backup']:
            journal['backup'] = str(snapshot(installed))
            journal['phase'] = 'backed_up'
            atomic_json(PREFIX / 'operation.json', journal)
    try:
        make_config(domain, owner, toolchain)
        journal['phase'] = 'migrating'
        atomic_json(PREFIX / 'operation.json', journal)
        manage(release, 'migrate', '--noinput')
        if manage(release, 'bootstrap_root', '--status').stdout.strip() == 'absent':
            password = password_prompt('Choose the website root password (hidden): ')
            manage(release, 'bootstrap_root', '--password-stdin', input=password + '\n')
        manage(release, 'check', '--deploy', '--fail-level', 'WARNING')
        manage(release, 'check_installation', '--latex')
        write_units(domain, network)
        activate_link(release)
        journal['phase'] = 'activating'
        atomic_json(PREFIX / 'operation.json', journal)
        service('start')
        wait_ready(domain, manifest['version'], network['port'])
        if network['proxy'] == 'managed': service('restart', 'papertrail-proxy')
        run(['systemctl', 'enable', 'papertrail.service', *(['papertrail-proxy.service'] if network['proxy'] == 'managed' else [])])
        atomic_json(PREFIX / 'installation.json', state_for(manifest, domain, network))
        (PREFIX / 'operation.json').unlink()
    except BaseException:
        service('stop', check=False)
        raise
    print(f'Installed Papertrail {manifest["version"]}. Open https://{domain}/ and sign in as root.')
    print('Verify certificate issuance with: sudo papertrail check --public')
    print(f'Application listener: 127.0.0.1:{network["port"]}; proxy: {network["proxy"]}.')
    if network['proxy'] == 'external':
        print('Configure/reload the existing HTTPS proxy using /etc/papertrail/proxy-snippet.caddy or proxy-snippet.nginx. Public access is not ready until that route is installed.')
    if journal['backup']: print('Pre-upgrade backup: ' + journal['backup'])


def restore(args):
    backup = Path(args.backup).resolve()
    record, saved, manifest = inspect_backup(backup)
    if args.confirm_restore != record['id']:
        raise DeploymentError(f'Restore replaces current accounts and papers with this snapshot. Repeat with --confirm-restore {record["id"]}')
    installed = read_json(PREFIX / 'installation.json')
    if not installed: raise DeploymentError('Install this backup’s release on the destination first, then restore. See DEPLOYMENT.md.')
    network = network_settings(installed)
    if version(saved['version']) < version('0.30.0') and network != network_settings():
        raise DeploymentError('This backup predates configurable ports/proxies. Restore it on a legacy managed-proxy installation at port 8765; for this managed proxy, first use set-port --port 8765. No data was changed.')
    preflight(manifest, network['proxy'])
    release = prepare_release(backup / 'release.tar.gz', manifest)
    toolchain = prepare_latex(release)
    staged = DATA.parent / ('.papertrail-restore-' + secrets.token_hex(6))
    unpack_runtime(backup / 'runtime.tar.gz', staged)
    stopped()
    previous = snapshot(installed, recovery=(PREFIX / 'operation.json').exists())
    atomic_json(PREFIX / 'operation.json', {'kind': 'restore', 'backup': str(backup), 'previous': str(previous)})
    try:
        postgres('dropdb', '--if-exists', '--force', 'papertrail')
        provision_database()
        with (backup / 'database.dump').open('rb') as stream:
            as_user(['pg_restore', '--exit-on-error', '--no-owner', '--no-privileges', '--host=/var/run/postgresql', '--dbname=papertrail'], stdin=stream)
        old_data = DATA.parent / ('papertrail-before-restore-' + secrets.token_hex(6))
        DATA.rename(old_data)
        staged.rename(DATA)
        run(['chown', '-R', USER + ':' + USER, DATA])
        config = read_json(backup / 'config.json')
        config.update(PAPER_HOSTS=installed['domain'], PAPER_PUBLIC_URL='https://' + installed['domain'],
                      PAPER_RUNTIME=str(DATA), PAPER_LATEX_ROOT=str(toolchain), PAPER_SSH_KNOWN_HOSTS=str(CONFIG / 'known_hosts'),
                      PGHOST='/var/run/postgresql', PGUSER=USER, PGDATABASE='papertrail', PGPORT='5432', PGSSLMODE='disable')
        atomic_json(CONFIG / 'config.json', config, pwd.getpwnam(USER))
        shutil.copyfile(backup / 'known_hosts', CONFIG / 'known_hosts')
        # Email sender file stays in the runtime; links use the restored host's URL.
        manage(release, 'check_installation', '--latex')
        write_units(installed['domain'], network)
        activate_link(release)
        service('start')
        wait_ready(installed['domain'], saved['version'], network['port'])
        if network['proxy'] == 'managed': service('restart', 'papertrail-proxy')
        saved['domain'] = installed['domain']
        saved.update(network)
        atomic_json(PREFIX / 'installation.json', saved)
        (PREFIX / 'operation.json').unlink()
    except BaseException:
        service('stop', check=False)
        raise
    print('Restored code and data together. Previous snapshot: ' + str(previous))
    print('Previous runtime retained at: ' + str(old_data))


def change_port(installed, target, pending=None):
    target = port_number(target)
    original = pending['original'] if pending else installed
    old = network_settings(original)
    if pending and (pending.get('kind') != 'port' or pending['target'] != target):
        raise DeploymentError('Resume the interrupted port change with its original --port value.')
    if not pending and target == old['port']:
        print(f'Application port is already {target}.')
        return
    if not pending: check_port(target)  # Reject another listener before stopping ours.
    was_running = pending['was_running'] if pending else running()
    operation = pending or {'kind': 'port', 'original': original, 'target': target, 'was_running': was_running}
    atomic_json(PREFIX / 'operation.json', operation)
    changed = {**old, 'port': target}
    try:
        stopped()
        check_port(target)
        security_checks(target, changed['proxy'])
        write_units(original['domain'], changed)
        if was_running:
            service('start')
            wait_ready(original['domain'], original['version'], target)
        if changed['proxy'] == 'managed': service('try-restart', 'papertrail-proxy')
        atomic_json(PREFIX / 'installation.json', {**original, **changed})
        (PREFIX / 'operation.json').unlink()
    except BaseException:
        try:
            stopped()
            write_units(original['domain'], old)
            atomic_json(PREFIX / 'installation.json', original)
            if was_running:
                service('start')
                wait_ready(original['domain'], original['version'], old['port'])
            if old['proxy'] == 'managed': service('try-restart', 'papertrail-proxy')
            (PREFIX / 'operation.json').unlink()
        except BaseException:
            print('Port recovery is incomplete. Retry the same set-port command; the recovery journal was retained.', file=sys.stderr)
        raise
    print(f'Application port changed to 127.0.0.1:{target}. Accounts and paper data are unchanged.')
    if changed['proxy'] == 'external':
        print('Update/reload your existing HTTPS proxy using /etc/papertrail/proxy-snippet.caddy or proxy-snippet.nginx; its old route still points to the previous port.')


@contextmanager
def deployment_lock():
    directory(PREFIX, mode=0o755)
    with (PREFIX / 'deployment.lock').open('a') as stream:
        os.fchmod(stream.fileno(), 0o600)
        try: fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: raise DeploymentError('Another installation operation is running.') from None
        yield


def parser():
    cli = argparse.ArgumentParser(description=__doc__, epilog='See paper_platform/DEPLOYMENT.md. No command deploys to the current SSH preview.')
    commands = cli.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('package', help='Build a portable release (unprivileged; needs Node 22.12+ and npm).')
    prepare.add_argument('--output', type=Path)
    plan = commands.add_parser('plan', help='Validate a package and report the upgrade path without changes.')
    plan.add_argument('--bundle', required=True)
    for name in ('install', 'upgrade'):
        sub = commands.add_parser(name, help='Install/resume a compatible release; requires sudo on the destination.')
        sub.add_argument('--bundle', required=True)
        sub.add_argument('--domain', help='Required on first installation; DNS hostname pointing at this server.')
        sub.add_argument('--port', type=port_number, help='Loopback application port (default: 8765 on first installation; retained on upgrade).')
        sub.add_argument('--proxy', choices=('managed', 'external'), help='Manage Caddy on 80/443, or use an existing HTTPS proxy. Retained on upgrade.')
    port = commands.add_parser('set-port', help='Change the local application port, retaining data and restoring the previous port on failure.')
    port.add_argument('--port', type=port_number, required=True)
    for name in ('start', 'stop', 'status', 'backup', 'reset-root', 'abort-upgrade'):
        commands.add_parser(name)
    check = commands.add_parser('check')
    check.add_argument('--public', action='store_true', help='Also verify the public HTTPS certificate and endpoint.')
    commands.add_parser('email-status', help='Report email configuration without exposing credentials.')
    email = commands.add_parser('configure-email', help='Save private Resend settings; restart the service to activate them.')
    email.add_argument('--from', dest='sender', required=True)
    email.add_argument('--url', required=True)
    email.add_argument('--key-stdin', action='store_true', required=True, help='Read the key through a private pipe.')
    recover = commands.add_parser('restore', help='Restore a trusted completed backup including matching application code.')
    recover.add_argument('--backup', required=True)
    recover.add_argument('--confirm-restore', help='Exact backup ID to confirm replacing current data.')
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == 'package':
        if os.geteuid() == 0: raise DeploymentError('Build packages as a normal user; use sudo only on the destination.')
        node = run(['node', '--version']).stdout.strip().removeprefix('v').split('.')
        if tuple(map(int, node[:2])) < (22, 12): raise DeploymentError('Node 22.12+ is required to build the frontend.')
        run(['npm', '--prefix', APP / 'frontend', 'ci'])
        frontend = APP / '.runtime/deployment-build'
        run(['npm', '--prefix', APP / 'frontend', 'run', 'build', '--', '--outDir', frontend, '--emptyOutDir'])
        output = args.output or APP / '.runtime/releases' / ('papertrail-' + read_json(APP / 'release.json')['version'] + '.tar.gz')
        manifest = build_bundle(APP, frontend, output)
        print(f'{output}\nVersion {manifest["version"]}; release {manifest["release_id"]}')
        return
    if args.command == 'plan':
        manifest = inspect_bundle(Path(args.bundle))
        installed = read_json(PREFIX / 'installation.json')
        print(json.dumps({'action': compatible(manifest, installed), 'installed': (installed or {}).get('version'),
                          'target': manifest['version'], 'upgrade_from': manifest['upgrade_from'], 'release_id': manifest['release_id']}, indent=2))
        return
    if os.geteuid() != 0: raise DeploymentError('Run this command with sudo on the destination server.')
    with deployment_lock():
        if args.command in ('install', 'upgrade'): return install_or_upgrade(args)
        installed = read_json(PREFIX / 'installation.json')
        journal = read_json(PREFIX / 'operation.json')
        if args.command == 'status':
            print(json.dumps({'installation': installed, 'interrupted_operation': journal, 'running': running()}, indent=2))
            return
        if args.command == 'stop': return stopped()
        if not installed: raise DeploymentError('No completed managed installation exists. Resume the original install command.')
        if args.command == 'restore': return restore(args)
        if args.command == 'set-port':
            if journal and journal.get('kind') != 'port':
                raise DeploymentError('Finish the interrupted installation before changing ports.')
            verify_installed(installed)
            return change_port(installed, args.port, journal)
        if args.command == 'abort-upgrade':
            if not journal or journal.get('kind') != 'upgrade' or journal.get('phase') != 'preparing' or journal.get('backup'):
                raise DeploymentError('Only preparation before backup/migration can be aborted. Otherwise resume or restore.')
            verify_installed(installed)
            (PREFIX / 'operation.json').unlink()
            print('Preparation aborted. The installed release and database were not changed. Use start if needed.')
            return
        if journal: raise DeploymentError('An interrupted operation exists. Resume the exact install/upgrade or restore its completed backup.')
        release = verify_installed(installed)
        if args.command == 'email-status':
            print(manage(release, 'configure_email', '--status').stdout.strip())
        elif args.command == 'configure-email':
            if sys.stdin.isatty():
                raise DeploymentError('--key-stdin requires a private pipe.')
            key = sys.stdin.readline(1002).rstrip('\n')
            print(manage(release, 'configure_email', '--from', args.sender, '--url', args.url,
                         '--key-stdin', input=key + '\n').stdout.strip())
        elif args.command == 'start':
            network = network_settings(installed)
            manage(release, 'check_installation', '--latex')
            service('start'); wait_ready(installed['domain'], installed['version'], network['port'])
            if network['proxy'] == 'managed': service('start', 'papertrail-proxy')
        elif args.command == 'check':
            manage(release, 'check', '--deploy', '--fail-level', 'WARNING')
            manage(release, 'check_installation', '--latex')
            ready(installed['domain'], installed['version'], args.public, network_settings(installed)['port'])
            print('Configuration, database, schema, LaTeX sandbox and readiness checks passed.' + (' Public TLS verified.' if args.public else ''))
        elif args.command == 'backup':
            was_running = running()
            stopped()
            try: print(snapshot(installed))
            finally:
                if was_running: service('start')
        elif args.command == 'reset-root':
            password = password_prompt('New root password (hidden): ')
            manage(release, 'bootstrap_root', '--reset-password', '--password-stdin', input=password + '\n')
            print('Root password reset; other sessions and owned agents invalidated.')


if __name__ == '__main__':
    try:
        main()
    except (DeploymentError, OSError, ValueError, KeyError, tarfile.TarError) as error:
        print('Error: ' + str(error), file=sys.stderr)
        sys.exit(1)
