"""Two-command source installation. No application imports before dependencies exist."""
import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import warnings
from urllib.request import urlopen

from deploy.release import DeploymentError, build_bundle, digest, inspect_bundle, version
from deploy.manage import atomic_json, domain_name
from deploy.platforms import supported_os, system_python
from deploy.network import check_port, network_settings
from runtime_lock import RuntimeLock, RuntimeInUse, check_available

APP = Path(__file__).resolve().parent
STATE = APP / '.runtime/launcher/installation.json'
LOCAL_CONFIG = APP / '.runtime/launcher/local.json'
JOURNAL = APP / '.runtime/launcher/installing.json'
SYSTEM_MANAGER = Path('/opt/papertrail/current/deploy/manage.py')


def execute(args, *, env=None, capture=False, input=None, pass_fds=()):
    result = subprocess.run([str(a) for a in args], env=env, cwd=APP,
                            text=True, input=input, stdout=subprocess.PIPE if capture else None, pass_fds=pass_fds)
    if result.returncode:
        raise DeploymentError(f'{Path(str(args[0])).name} failed (exit {result.returncode}). Correct the error above and retry.')
    return result.stdout.strip() if capture else None


def administrator(args, **kwargs):
    prefix = [] if os.geteuid() == 0 else ['sudo', '--']
    if prefix and not shutil.which('sudo'):
        raise DeploymentError('Administrator access is required to install missing system packages or manage HTTPS. Ask your administrator.')
    return execute(prefix + [str(a) for a in args], **kwargs)


def read_state():
    if not STATE.exists():
        return None
    info = STATE.lstat()
    if STATE.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise DeploymentError('Installation record must be owned by this user with permissions 0600.')
    state = json.loads(STATE.read_text())
    if state.get('format') != 1 or state.get('mode') not in ('local', 'https'):
        raise DeploymentError('Unsupported installation record. Use a compatible installer.')
    if state.get('layout') != 2 and state['mode'] == 'local' and state.get('config') != str(LOCAL_CONFIG):
        raise DeploymentError('This installation was moved. Restore its original path; runtime paths and virtual environments are not relocatable.')
    return state


def ask(prompt, default=''):
    if not sys.stdin.isatty():
        raise DeploymentError('Interactive setup needs a terminal. Supply the documented flags for unattended setup.')
    return input(prompt).strip() or default


def distro():
    values = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
    return values.get('ID', '').strip('"'), values.get('VERSION_ID', '').strip('"')


def prerequisites(mode, no_system_packages=False, proxy='managed'):
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise DeploymentError('This release supports Linux x86_64 (including Linux under WSL2). The LaTeX sandbox requires Linux.')
    if mode == 'https' and not supported_os(distro()):
        raise DeploymentError('HTTPS installation supports Ubuntu 24.04, Debian 12/13 and RHEL 9. Use local mode on other Linux systems.')
    if distro()[0] == 'rhel' and supported_os(distro()):
        if mode == 'local':
            needed = ('git', 'ssh', 'ssh-keygen', 'curl', 'tar', 'sha256sum', 'bwrap', 'prlimit', 'tmux')
            venv_ok = subprocess.run([sys.executable, '-c', 'import venv, ensurepip'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            if all(shutil.which(name) for name in needed) and venv_ok:
                return  # An equipped HPC account needs neither sudo nor system Python.
            if no_system_packages:
                raise DeploymentError('Missing system prerequisites for local mode. Ask your administrator to install the tools listed in --help.')
        try: python = system_python()
        except DeploymentError:
            if no_system_packages: raise
            administrator(['dnf', 'install', '-y', 'python3.11', 'python3.11-pip'])
            python = system_python()
        administrator([python, APP / 'deploy/platforms.py', mode, '--proxy', proxy,
                       *(['--no-system-packages'] if no_system_packages else [])])
        return
    needed = ['git', 'ssh', 'ssh-keygen', 'curl', 'tar', 'sha256sum', 'bwrap', 'prlimit']
    needed += ['tmux'] if mode == 'local' else ['psql', 'pg_dump', 'pg_restore', 'createdb', 'dropdb', 'systemctl', 'runuser']
    if mode == 'https' and proxy == 'managed': needed.append('caddy')
    missing = [name for name in needed if not shutil.which(name)]
    venv_ok = subprocess.run([sys.executable, '-c', 'import venv, ensurepip'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if mode == 'https':
        try: system_python()
        except DeploymentError: venv_ok = False
    if not venv_ok:
        missing.append('python3-venv')
    if missing:
        if no_system_packages or distro()[0] not in ('ubuntu', 'debian') or not shutil.which('apt-get'):
            raise DeploymentError('Missing system prerequisites: ' + ', '.join(missing) + '. Ask your administrator to install these, then rerun ./install.sh.')
        packages = ['python3-venv', 'python3-pip', 'git', 'openssh-client', 'curl', 'ca-certificates', 'tar', 'xz-utils', 'bubblewrap', 'util-linux', 'tmux']
        if mode == 'https':
            packages += ['postgresql', 'postgresql-client', *(['caddy'] if proxy == 'managed' else [])]
        print('Installing missing system prerequisites: ' + ', '.join(missing), flush=True)
        administrator(['apt-get', 'update'])
        # A fresh Caddy package must not start its default website on port 80.
        # Only create/remove our own temporary mask; preserve any existing service.
        mask = mode == 'https' and proxy == 'managed' and not shutil.which('caddy')
        if mask:
            existing = subprocess.run(['systemctl', 'show', 'caddy.service', '-p', 'LoadState', '--value'], capture_output=True, text=True)
            if existing.stdout.strip() not in ('not-found', ''):
                raise DeploymentError('Existing Caddy service detected. Preserve its configuration and install dependencies manually before retrying.')
            administrator(['systemctl', 'mask', '--runtime', 'caddy.service'])
        try:
            administrator(['apt-get', 'install', '-y', *packages])
        finally:
            if mask:
                administrator(['systemctl', 'unmask', '--runtime', 'caddy.service'])
        if mask:
            # Only the default service from the package we just installed is ours
            # to disable. Otherwise it could claim 80/443 on the next reboot.
            administrator(['systemctl', 'disable', '--now', 'caddy.service'])
        remaining = [name for name in needed if not shutil.which(name)]
        if remaining:
            raise DeploymentError('System installation did not provide: ' + ', '.join(remaining))
    if mode == 'https':
        administrator(['systemctl', 'enable', '--now', 'postgresql'])


def usable_node(env):
    try:
        output = subprocess.run(['node', '--version'], env=env, capture_output=True, text=True, check=True).stdout
        return tuple(map(int, output.strip().lstrip('v').split('.'))) >= (22, 12, 0) and bool(shutil.which('npm', path=env['PATH']))
    except (OSError, ValueError, subprocess.CalledProcessError):
        return False


def node_environment():
    env = dict(os.environ)
    env['PIP_NO_INPUT'] = '1'
    if usable_node(env):
        return env
    tools = APP / '.runtime/tools'
    tools.mkdir(parents=True, exist_ok=True, mode=0o700)
    for folder in sorted(tools.glob('node-v*-linux-x64'), reverse=True):
        env['PATH'] = str(folder / 'bin') + os.pathsep + os.environ.get('PATH', '')
        if usable_node(env):
            return env
    print('Downloading a private Node 22 installation from nodejs.org; system Node is unchanged.', flush=True)
    base = 'https://nodejs.org/dist/latest-v22.x/'
    with urlopen(base + 'SHASUMS256.txt', timeout=60) as response:
        sums = response.read(1024 * 1024).decode()
    entries = re.findall(r'^([a-f0-9]{64})\s+(node-v22\.\d+\.\d+-linux-x64\.tar\.xz)$', sums, re.M)
    if len(entries) != 1:
        raise DeploymentError('Could not identify the official Node archive/checksum.')
    checksum, name = entries[0]
    with tempfile.TemporaryDirectory(prefix='node-', dir=tools) as directory:
        archive = Path(directory) / name
        with urlopen(base + name, timeout=60) as response, archive.open('wb') as stream:
            shutil.copyfileobj(response, stream)
        if digest(archive.read_bytes()) != checksum:
            raise DeploymentError('Node download checksum mismatch; nothing installed.')
        if not hasattr(tarfile, 'data_filter'):
            raise DeploymentError('Install current Python security patches (tarfile.data_filter is required).')
        with tarfile.open(archive) as source:
            source.extractall(Path(directory) / 'unpacked', filter='data')
        folder_name = name.removesuffix('.tar.xz')
        destination = tools / folder_name
        if destination.exists():
            raise DeploymentError('Incomplete private Node installation exists; inspect ' + str(destination))
        (Path(directory) / 'unpacked' / folder_name).rename(destination)
    env['PATH'] = str(destination / 'bin') + os.pathsep + os.environ.get('PATH', '')
    if not usable_node(env):
        raise DeploymentError('Private Node does not run on this system; ask your administrator for Node 22.12+.')
    return env


def source_files():
    """Allowlisted source only; never enumerate runtime secrets or local token scripts."""
    paths = [p for p in APP.iterdir() if p.is_file() and p.suffix in ('.py', '.sh', '.json', '.txt', '.md', '.tex')]
    for name in ('config', 'workspace', 'deploy', 'frontend/src'):
        paths += [p for p in (APP / name).rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    paths += [p for p in (APP / 'frontend').iterdir() if p.is_file() and p.suffix in ('.json', '.html', '.ts')]
    if any(p.is_symlink() for p in paths):
        raise DeploymentError('Installation source must not contain symbolic links.')
    return {p.relative_to(APP).as_posix(): p for p in sorted(set(paths))}


def source_identity():
    checksums = {name: digest(path.read_bytes()) for name, path in source_files().items()}
    for name in ('install.sh', 'run.sh'):
        if (APP.parent / name).exists():
            checksums['root/' + name] = digest((APP.parent / name).read_bytes())
    return digest(json.dumps(checksums, sort_keys=True).encode()), {k: v for k, v in checksums.items() if k.startswith('workspace/migrations/')}


def save_source_archive(path):
    """Local recovery needs the original two entry scripts and frontend source too."""
    files = {'paper_platform/' + name: source for name, source in source_files().items()}
    files.update({name: APP.parent / name for name in ('install.sh', 'run.sh') if (APP.parent / name).exists()})
    if path.exists():
        with tarfile.open(path) as archive:
            if set(archive.getnames()) != set(files) or any(not item.isfile() for item in archive):
                raise DeploymentError('Existing local source archive is invalid.')
            if any(digest(archive.extractfile(name).read()) != digest(source.read_bytes()) for name, source in files.items()):
                raise DeploymentError('Existing local source archive differs from this release.')
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix('.pending')
    try:
        with tarfile.open(temporary, 'w:gz') as archive:
            for name, source in sorted(files.items()):
                archive.add(source, arcname=name, recursive=False)
        temporary.chmod(0o600)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def check_upgrade(state, release, identity, migrations):
    if not state or state['mode'] != 'local':
        return
    old, new = version(state['version']), version(release['version'])
    if new < old:
        raise DeploymentError('Downgrade refused. Restore matching application code and data from backup.')
    if old == new and state['source_digest'] != identity:
        raise DeploymentError('Installed version has different source contents. Publish a new patch version before reinstalling.')
    if old != new and not version(release['upgrade_from']['min']) <= old < version(release['upgrade_from']['max_exclusive']):
        raise DeploymentError('Unsupported upgrade jump. Install a compatible intermediate release.')
    if any(migrations.get(k) != v for k, v in state['migrations'].items()):
        raise DeploymentError('Existing migrations were changed or removed; installation refused.')


def local_environment():
    env = dict(os.environ)
    env['PAPER_CONFIG_FILE'] = str(LOCAL_CONFIG)
    return env


def local_manage(*args, env=None, **kwargs):
    return execute([APP / '.venv/bin/python', APP / 'manage.py', *args], env=env or local_environment(), **kwargs)


def local_backup(runtime, state):
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(3)
    backup = APP / '.runtime/backups' / name
    backup.mkdir(parents=True, mode=0o700)
    shutil.copytree(runtime, backup / 'runtime', symlinks=True, ignore=shutil.ignore_patterns('*.lock'))
    if LOCAL_CONFIG.exists():
        shutil.copy2(LOCAL_CONFIG, backup / 'local.json')
    if state:
        inspect_bundle(Path(state['bundle']))
        source_archive = Path(state['source_archive'])
        if digest(source_archive.read_bytes()) != state['source_archive_checksum']:
            raise DeploymentError('Previous local source archive checksum failed; refusing an upgrade without recoverable source.')
        shutil.copy2(STATE, backup / 'installation.json')
        shutil.copy2(state['bundle'], backup / 'release.tar.gz')
        shutil.copy2(source_archive, backup / 'source.tar.gz')
    print('Pre-install backup: ' + str(backup), flush=True)
    return str(backup)


def install_local(args, state):
    args.port = args.port or (state or {}).get('port', 8766)
    release = json.loads((APP / 'release.json').read_text())
    identity, migrations = source_identity()
    check_upgrade(state, release, identity, migrations)
    journal = json.loads(JOURNAL.read_text()) if JOURNAL.exists() else None
    if journal and (journal['version'] != release['version'] or journal['source_digest'] != identity):
        raise DeploymentError('An interrupted installation exists. Restore its exact source revision and rerun ./install.sh; do not delete the installation journal.')
    runtime = APP / '.runtime/preview'
    check_available(runtime)
    with RuntimeLock(runtime / 'service.lock'):
        if state and state['version'] == release['version'] and not journal and not args.repair:
            local_manage('check_installation', '--latex')
            print('This version is already installed. Root password, papers and settings are unchanged. Run ./run.sh')
            return
        backup = journal['backup'] if journal else local_backup(runtime, state) if (runtime / 'accounts.sqlite3').exists() else None
        if not journal:
            atomic_json(JOURNAL, {'version': release['version'], 'source_digest': identity, 'backup': backup, 'port': args.port})
        prerequisites('local', args.no_system_packages)
        env = node_environment()
        print('Installing Python and frontend dependencies from lock files.', flush=True)
        if not (APP / '.venv/bin/python').exists():
            execute([sys.executable, '-m', 'venv', APP / '.venv'])
        execute([APP / '.venv/bin/python', '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '-r', APP / 'requirements.lock.txt'])
        execute(['npm', '--prefix', APP / 'frontend', 'ci'], env=env)
        execute(['npm', '--prefix', APP / 'frontend', 'run', 'build'], env=env)
        if not LOCAL_CONFIG.exists():
            atomic_json(LOCAL_CONFIG, {'PAPER_PRODUCTION': '0', 'PAPER_DEMO_LOGIN': '0',
                'PAPER_SECRET_KEY': secrets.token_urlsafe(64), 'PAPER_RUNTIME': str(runtime),
                'PAPER_LATEX_ROOT': str(APP / '.runtime/latex'), 'PAPER_HOSTS': 'localhost,127.0.0.1'})
        # Config values are authoritative, including during compiler bootstrap.
        latex_env = dict(os.environ, PAPER_LATEX_ROOT=str(APP / '.runtime/latex'))
        execute(['bash', APP / 'latex-setup.sh'], env=latex_env)
        local_manage('migrate', '--noinput')
        root_args = ['bootstrap_root'] + (['--password-stdin'] if args.root_password_stdin else [])
        local_manage(*root_args)
        local_manage('check_installation', '--latex')
        bundle = APP / '.runtime/releases' / f'papertrail-{release["version"]}-{identity[:12]}.tar.gz'
        if not bundle.exists():
            build_bundle(APP, APP / 'frontend/dist', bundle)
        else:
            inspect_bundle(bundle)
        if source_identity()[0] != identity:
            raise DeploymentError('Source changed during installation. Restore the original source before resuming.')
        source_archive = bundle.with_name('source-' + bundle.name)
        save_source_archive(source_archive)
        atomic_json(STATE, {'format': 1, 'mode': 'local', 'version': release['version'],
            'source_digest': identity, 'migrations': migrations, 'config': str(LOCAL_CONFIG),
            'port': args.port, 'bundle': str(bundle), 'backup': backup,
            'source_archive': str(source_archive), 'source_archive_checksum': digest(source_archive.read_bytes())})
        JOURNAL.unlink()
        print(f'Installed Papertrail {release["version"]}. Sign in as root with the password you chose.\nNext: ./run.sh')


def install_https(args, state):
    args.port = args.port or (state or {}).get('port', 8765)
    if args.root_password_stdin:
        raise DeploymentError('--root-password-stdin applies to local installations; HTTPS setup prompts privately.')
    if args.repair:
        raise DeploymentError('--repair applies to local setup. Managed HTTPS uses the recorded package resume/restore procedure.')
    if os.geteuid() == 0:
        raise DeploymentError('Run ./install.sh as your regular user. It uses sudo only for system provisioning.')
    domain = domain_name(args.domain or (state or {}).get('domain') or ask('Public hostname (e.g. papers.example.org): '))
    proxy = args.proxy or (state or {}).get('proxy')
    if not proxy:
        choice = ask('HTTPS: [1] Papertrail manages ports 80/443, [2] existing web proxy owns 443 [1]: ', '1') if sys.stdin.isatty() else '1'
        if choice not in ('1', '2'): raise DeploymentError('Choose 1 or 2 for HTTPS proxy ownership.')
        proxy = {'1':'managed', '2':'external'}[choice]
    if state and proxy != state.get('proxy', 'managed'):
        raise DeploymentError('The installed proxy mode is preserved; use its recorded mode.')
    prerequisites('https', args.no_system_packages, proxy)
    env = node_environment()
    identity, _ = source_identity()
    release = json.loads((APP / 'release.json').read_text())
    bundle = APP / '.runtime/releases' / f'papertrail-{release["version"]}-{identity[:12]}.tar.gz'
    if not bundle.exists():
        execute([sys.executable, APP / 'deploy/manage.py', 'package', '--output', bundle], env=env)
    inspect_bundle(bundle)
    administrator([system_python(), APP / 'deploy/manage.py', 'install', '--bundle', bundle,
                   '--domain', domain, '--port', str(args.port), '--proxy', proxy])
    atomic_json(STATE, {'format': 1, 'mode': 'https', 'domain': domain, 'version': release['version'],
                       'port': args.port, 'proxy': proxy})
    print('Application installed. Next: ./run.sh (optional email setup and service status).')
    if proxy == 'external':
        print('Public HTTPS also needs the generated route installed in your existing proxy; see /etc/papertrail/proxy-snippet.caddy or proxy-snippet.nginx.')


def build_private(layout, identity):
    from deploy import private_runtime
    path = layout.temp / ('build-' + identity[:24])
    output = layout.cache / ('release-' + identity + '.tar.gz')
    if output.exists():
        inspect_bundle(output)
        return output
    if path.exists(): layout.remove_partial(path)
    layout.artifact(path)
    path.mkdir(mode=0o700)
    for name, source in source_files().items():
        destination = path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    spec = private_runtime.pins()['node']
    node = private_runtime.tool(layout, 'node', spec, spec['directory'] + '/bin/node')
    env = dict(layout.environment(), PATH=str(node.parent) + os.pathsep + os.environ.get('PATH', ''))
    execute([node.parent/'npm', '--prefix', path/'frontend', 'ci'], env=env, pass_fds=layout.lock_fds)
    execute([node.parent/'npm', '--prefix', path/'frontend', 'run', 'build'], env=env, pass_fds=layout.lock_fds)
    temporary = output.with_suffix('.partial')
    temporary.unlink(missing_ok=True)
    build_bundle(path, path/'frontend/dist', temporary)
    inspect_bundle(temporary)
    if source_identity()[0] != identity:
        raise DeploymentError('Source changed during installation. Restore its original revision before retrying.')
    temporary.replace(output)
    layout.remove_partial(path)
    return output


def install_private(args, state):
    from deploy.storage import Layout, read_json
    from deploy.portable import install as private_install
    if args.repair:
        raise DeploymentError('--repair applies to legacy local layouts. Private layouts automatically rebuild interrupted artifacts; completed releases require trusted recovery.')
    pending = read_json(STATE.with_name('destination.json')) or {}
    destination = args.install_dir or (state or pending).get('install_dir')
    layout = Layout(destination)
    if state and state.get('layout') != 2:
        raise DeploymentError('This checkout belongs to a legacy installation. Keep its existing upgrade path or use a separate clone for a new private installation; data is not migrated automatically.')
    if state and Path(state['install_dir']) != layout.root:
        raise DeploymentError('The saved installation directory is preserved. Moving an installed database/runtime requires an explicit migration.')
    if (layout.control/'port-change.json').exists():
        raise DeploymentError('A port change is interrupted. Resume ./run.sh --set-port with its original target before installation.')
    layout.check()
    identity, migrations = source_identity()
    with layout.lock():
        installed = read_json(layout.installation)
        if installed:
            check_upgrade(dict(installed, mode='local'), json.loads((APP/'release.json').read_text()), identity, migrations)
        record = private_install(layout, args, identity, lambda: build_private(layout, identity))
        atomic_json(STATE, record)
        STATE.with_name('destination.json').unlink(missing_ok=True)
    print('Next: ./run.sh (optional email setup can be skipped).')


def run_private(args, pointer):
    from deploy.storage import Layout, read_json
    from deploy import portable
    layout = Layout(pointer['install_dir']); layout.check()
    with layout.lock():
        state = read_json(layout.installation)
        if not state: raise DeploymentError('Installation is incomplete. Rerun ./install.sh.')
        atomic_json(STATE, state)
        email_flags = args.configure_email or args.email_from or args.email_url or args.email_key_stdin
        action = args.action or 'start'
        if args.restore:
            if email_flags or args.skip_email: raise DeploymentError('Run restore separately from email options.')
            portable.restore(layout, args.restore)
            atomic_json(STATE, read_json(layout.installation)); return
        if layout.operation.exists() and action not in ('stop','status'):
            raise DeploymentError('An interrupted installation/restore exists. Resume the original install or restore command.')
        if args.set_port is not None:
            if email_flags or args.skip_email: raise DeploymentError('Run --set-port separately from email options.')
            portable.change_port(layout, state, args.set_port)
            atomic_json(STATE, read_json(layout.installation)); return
        if (args.skip_email and email_flags) or (action not in ('start','restart') and email_flags):
            raise DeploymentError('Email configuration applies to start/restart and cannot be combined with --skip-email.')
        if args.email_key_stdin and not args.email_from:
            raise DeploymentError('--email-key-stdin requires --email-from.')
        if action == 'status':
            print(json.dumps({'installation':state,'running':portable.active(layout,state),
                              'interrupted':read_json(layout.operation)},indent=2));return
        if action == 'stop':portable.stop(layout,state,all_services=True);return
        if action == 'check':portable.manage(layout,state,'check_installation','--latex');return
        if action == 'backup':
            was_running = portable.active(layout,state)
            backup = portable.snapshot(layout,state)
            if was_running:portable.start(layout,state)
            print('Backup: '+str(backup));return
        if (layout.control/'port-change.json').exists():
            raise DeploymentError('Port change interrupted. Retry ./run.sh --set-port with the recorded target.')
        changed = email_setup(args,state)
        if action == 'restart' or changed:portable.stop(layout,state)
        portable.start(layout,state)
        url = 'https://'+state['domain']+'/' if state['mode']=='https' else f'http://127.0.0.1:{state["port"]}/'
        print('Host: '+socket.getfqdn()+'\nOpen '+url+'\nInstallation: '+str(layout.root))
        if state['mode']=='local':
            print('On your own computer: ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:'+str(state['port'])+':127.0.0.1:'+str(state['port'])+' '+getpass.getuser()+'@'+socket.getfqdn())


def install(args):
    if os.geteuid() == 0:
        raise DeploymentError('Run ./install.sh as your regular OS user; it requests sudo only for system provisioning.')
    state = read_state()
    if args.install_dir or (state or {}).get('layout') == 2 or STATE.with_name('destination.json').exists():
        return install_private(args, state)
    if STATE.with_name('port-change.json').exists():
        raise DeploymentError('A port change is incomplete. Retry ./run.sh --set-port with its original target before installing.')
    if state and state['mode'] == 'https':
        state = sync_https_state(state)
    mode = args.mode or (state or {}).get('mode')
    if not mode:
        choice = ask('Installation: [1] local / SSH tunnel, [2] public HTTPS [1]: ', '1')
        if choice not in ('1', '2'):
            raise DeploymentError('Choose 1 or 2, or pass --mode local|https.')
        mode = {'1': 'local', '2': 'https'}[choice]
    if state and state['mode'] != mode:
        raise DeploymentError('This checkout already belongs to another installation mode. Use a separate clone; data is not converted automatically.')
    saved_port = (state or {}).get('port', 8766 if mode == 'local' else 8765)
    if state and args.port is not None and args.port != saved_port:
        raise DeploymentError('Use ./run.sh --set-port PORT to change the installed port; reinstall preserves it.')
    if not state and JOURNAL.exists():
        saved_port = json.loads(JOURNAL.read_text()).get('port', saved_port)
        if args.port is not None and args.port != saved_port:
            raise DeploymentError(f'Resume the interrupted installation with port {saved_port}. Change it after installation.')
    if args.port is None:
        args.port = port_number(ask(f'Papertrail local application port [{saved_port}]: ', str(saved_port))) if not state and sys.stdin.isatty() else saved_port
    if not state: check_port(args.port)
    if args.domain and mode != 'https':
        raise DeploymentError('--domain requires --mode https.')
    if args.proxy and mode != 'https': raise DeploymentError('--proxy requires --mode https.')
    with RuntimeLock(APP / '.runtime/setup.lock'):
        (install_local if mode == 'local' else install_https)(args, state)


def backend_command(state, *args, **kwargs):
    if state and state.get('layout') == 2:
        from deploy.storage import Layout
        from deploy.portable import manage
        layout = Layout(state['install_dir']); layout.check(state['mode'])
        command = {'email-status': ['configure_email', '--status'], 'configure-email': ['configure_email']}.get(args[0], [args[0]])
        return manage(layout, state, *command, *args[1:], **kwargs)
    if state and state['mode'] == 'https':
        return administrator([SYSTEM_MANAGER.parents[1] / '.venv/bin/python', SYSTEM_MANAGER, *args], **kwargs)
    environment = local_environment() if state else dict(os.environ, PAPER_DEMO_LOGIN='0')
    return local_manage(*args, env=environment, **kwargs)


def sync_https_state(state):
    """The privileged installation is authoritative after direct manager commands."""
    record = json.loads(backend_command(state, 'status', capture=True)).get('installation')
    if not record:
        raise DeploymentError('Managed installation record is missing. Resume ./install.sh on its original host.')
    updated = {**state, **network_settings(record), 'version': record['version'], 'domain': record['domain']}
    atomic_json(STATE, updated)
    return updated


def launcher_environment(state):
    env = local_environment() if state else dict(os.environ)
    if state:
        env.update(PAPER_PORT=str(state['port']), PAPER_SESSION='papertrail-' + digest(str(APP).encode())[:12],
                   PAPER_RUNTIME=str(APP / '.runtime/preview'))
    return env


def local_running(env):
    """Reject another host or launcher before stopping this checkout's session."""
    runtime = Path(env['PAPER_RUNTIME'])
    ours = subprocess.run(['tmux', 'has-session', '-t', '=' + env['PAPER_SESSION']],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    try:
        check_available(runtime)
    except RuntimeInUse:
        lock = runtime / 'service.lock'
        owner = json.loads(lock.read_text()) if lock.exists() else {}
        if owner.get('host') != socket.getfqdn() or not ours:
            raise
        return True
    return ours


def set_local_port(state, target):
    journal = STATE.with_name('port-change.json')
    pending = json.loads(journal.read_text()) if journal.exists() else None
    if pending and pending['target'] != target:
        raise DeploymentError(f'Resume the interrupted port change: ./run.sh --set-port {pending["target"]}')
    original = pending['original'] if pending else state
    old_env = launcher_environment(original)
    active = local_running(old_env)  # Cross-host guard applies to recovery too.
    if not pending and target == original['port']:
        print(f'Application port is already {target}.')
        return
    if not pending: check_port(target)
    was_running = pending['was_running'] if pending else active
    atomic_json(journal, pending or {'original': original, 'target': target, 'was_running': was_running})
    updated = {**original, 'port': target}
    def launch(action, env):
        execute(['bash', APP / 'local-run.sh', '--' + action], env=env)
    try:
        if active: launch('stop', old_env)
        check_port(target)
        atomic_json(STATE, updated)
        if was_running: launch('start', launcher_environment(updated))
        journal.unlink()
    except BaseException:
        try:
            launch('stop', launcher_environment(updated))
            atomic_json(STATE, original)
            if was_running: launch('start', old_env)
            journal.unlink()
        except BaseException:
            print('Port recovery is incomplete. Retry the same --set-port command; its journal was retained.', file=sys.stderr)
        raise
    print(f'Application port changed to {target}. Accounts and paper data are unchanged.')
    print('Update any SSH tunnel to forward the new port. ' + ('The site has restarted.' if was_running else 'Run ./run.sh to start.'))


def set_port(args, state):
    if not state:
        raise DeploymentError('No saved installation. Run ./install.sh first.')
    if args.configure_email or args.email_from or args.email_url or args.email_key_stdin or args.skip_email:
        raise DeploymentError('Run --set-port separately from email configuration flags.')
    if JOURNAL.exists():
        raise DeploymentError('Installation is incomplete. Resume ./install.sh before changing its port.')
    with RuntimeLock(APP / '.runtime/setup.lock'):
        if state['mode'] == 'https':
            backend_command(state, 'set-port', '--port', str(args.set_port))
            sync_https_state(state)
        else:
            validate_local_source(state)
            set_local_port(state, args.set_port)


def validate_local_source(state):
    release = json.loads((APP / 'release.json').read_text())
    if release['version'] != state['version'] or source_identity()[0] != state['source_digest']:
        raise DeploymentError('Source differs from the installed version. Stop the service and run ./install.sh before starting.')


def email_setup(args, state):
    if args.skip_email:
        return False
    explicit = args.configure_email or args.email_from or args.email_url or args.email_key_stdin
    if not explicit and not sys.stdin.isatty():
        return False
    status_command = 'email-status' if state and state['mode'] == 'https' else 'configure_email'
    status_args = [] if status_command == 'email-status' else ['--status']
    status = json.loads(backend_command(state, status_command, *status_args, capture=True))
    if status['configured'] and not explicit:
        return False
    if not explicit and ask('Configure optional Resend email notifications now? [y/N]: ', 'n').lower() not in ('y', 'yes'):
        print('Email setup skipped. You can use ./run.sh --configure-email later.')
        return False
    default_url = 'https://' + state['domain'] if state and state['mode'] == 'https' else f'http://127.0.0.1:{(state or {}).get("port", 8766)}'
    sender = args.email_from or ask('Sender on your verified Resend domain (Enter to skip): ')
    if not sender:
        print('Email setup skipped; existing configuration is unchanged.')
        return False
    url = args.email_url or (default_url if args.email_key_stdin else ask(f'Website URL [{default_url}]: ', default_url))
    if state and state['mode'] == 'https' and url.rstrip('/') != default_url:
        raise DeploymentError('HTTPS notification links must use the installed website URL: ' + default_url)
    if args.email_key_stdin:
        if sys.stdin.isatty():
            raise DeploymentError('--email-key-stdin requires a private pipe, not a terminal.')
        key = sys.stdin.readline(1002).rstrip('\n')
    else:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            try:
                key = getpass.getpass('Resend API key (hidden; Enter to skip): ').strip()
            except (getpass.GetPassWarning, EOFError):
                raise DeploymentError('A private terminal is required. For automation, use --email-key-stdin.') from None
    if not key:
        print('Email setup skipped; existing configuration is unchanged.')
        return False
    command = 'configure-email' if state and state['mode'] == 'https' else 'configure_email'
    backend_command(state, command, '--from', sender, '--url', url, '--key-stdin', input=key + '\n')
    return True


def run_site(args):
    state = read_state()
    if not state and STATE.with_name('destination.json').exists():
        raise DeploymentError('Installation is incomplete. Rerun ./install.sh using the same source revision.')
    if state and state.get('layout') == 2:
        return run_private(args, state)
    if args.restore or args.action in ('backup','check'):
        raise DeploymentError('These lifecycle options require a new private installation. Use the documented legacy backup/check/restore procedure for this installation.')
    if args.set_port is not None:
        return set_port(args, state)
    action = args.action or 'start'
    if STATE.with_name('port-change.json').exists() and action in ('start', 'restart'):
        raise DeploymentError('A port change is incomplete. Retry ./run.sh --set-port with its original target.')
    if JOURNAL.exists() and action in ('start', 'restart'):
        raise DeploymentError('Installation is incomplete. Rerun ./install.sh using the same source version before starting.')
    email_flags = args.configure_email or args.email_from or args.email_url or args.email_key_stdin
    if (args.skip_email and email_flags) or (action in ('stop', 'status') and email_flags):
        raise DeploymentError('Email configuration applies to start/restart and cannot be combined with --skip-email.')
    if args.email_key_stdin and not args.email_from:
        raise DeploymentError('--email-key-stdin requires --email-from; optionally specify --email-url.')
    if not state and not (APP / '.venv/bin/python').exists():
        raise DeploymentError('Not installed. Run ./install.sh first.')
    if state and state['mode'] == 'local' and action in ('start', 'restart'):
        validate_local_source(state)
    if state and state['mode'] == 'https':
        if not SYSTEM_MANAGER.exists():
            raise DeploymentError('Managed installation is missing. Rerun ./install.sh on its original host.')
        changed = email_setup(args, state) if action in ('start', 'restart') else False
        if action == 'restart' or changed:
            backend_command(state, 'stop')
        backend_command(state, 'start' if action == 'restart' else action)
        if action in ('start', 'restart'):
            print('Open https://' + state['domain'] + '/ (sign in as root with your chosen password).')
        return
    env = launcher_environment(state)
    if action in ('start', 'restart'):
        runtime = Path(env.get('PAPER_RUNTIME', APP / '.runtime/preview'))
        try:
            check_available(runtime)
        except RuntimeInUse:
            # Configuration may only restart this checkout's own local session.
            lock = runtime / 'service.lock'
            owner = json.loads(lock.read_text()) if lock.exists() else {}
            ours = subprocess.run(['tmux', 'has-session', '-t', '=' + env.get('PAPER_SESSION', 'papertrail-preview')],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            if owner.get('host') != socket.getfqdn() or not ours:
                raise
    changed = email_setup(args, state) if action in ('start', 'restart') else False
    if action == 'restart' or changed:
        execute(['bash', APP / 'local-run.sh', '--stop'], env=env)
    execute(['bash', APP / 'local-run.sh', '--' + ('start' if action == 'restart' else action)], env=env)


def port_number(value):
    result = int(value)
    if not 1024 <= result <= 65535:
        raise argparse.ArgumentTypeError('Use a port between 1024 and 65535.')
    return result


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    setup = commands.add_parser('install')
    setup.add_argument('--mode', choices=('local', 'https'))
    setup.add_argument('--install-dir', metavar='PATH', help='Dedicated absolute installation directory for software, private dependencies, data, caches and backups.')
    setup.add_argument('--domain')
    setup.add_argument('--port', type=port_number, help='Local application port; prompts on first interactive setup (local default 8766, HTTPS default 8765).')
    setup.add_argument('--proxy', choices=('managed', 'external'))
    setup.add_argument('--no-system-packages', action='store_true')
    setup.add_argument('--root-password-stdin', action='store_true')
    setup.add_argument('--repair', action='store_true')
    run = commands.add_parser('run')
    actions = run.add_mutually_exclusive_group()
    for name in ('start', 'stop', 'restart', 'status'):
        actions.add_argument('--' + name, '-' + name, dest='action', action='store_const', const=name)
    actions.add_argument('--set-port', type=port_number, metavar='PORT', help='Change the installed application port and restart it if running.')
    actions.add_argument('--backup', dest='action', action='store_const', const='backup', help='Stop, make a complete private-layout backup, and restart if previously running.')
    actions.add_argument('--restore', metavar='BACKUP', help='Restore matching code and data from a private-layout backup.')
    actions.add_argument('--check', dest='action', action='store_const', const='check', help='Validate the installed application and LaTeX compiler.')
    run.add_argument('--configure-email', action='store_true')
    run.add_argument('--skip-email', action='store_true')
    run.add_argument('--email-from')
    run.add_argument('--email-url')
    run.add_argument('--email-key-stdin', action='store_true')
    return cli


def main(argv=None):
    os.umask(0o077)
    args = parser().parse_args(argv)
    try:
        (install if args.command == 'install' else run_site)(args)
        return 0
    except (DeploymentError, RuntimeInUse, OSError, ValueError, argparse.ArgumentTypeError, EOFError, tarfile.TarError) as error:
        print('Error: ' + str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\nCancelled. Existing accounts and saved configuration are retained.', file=sys.stderr)
        return 130


if __name__ == '__main__':
    sys.exit(main())
