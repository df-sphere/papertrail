"""OS-specific provisioning. Run preparation only on the selected destination."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy.release import DeploymentError

POSTGRES_DATA = Path('/var/lib/pgsql/data')


def operating_system():
    values = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
    return values.get('ID', '').strip('"'), values.get('VERSION_ID', '').strip('"')


def supported_os(value):
    name, version = value
    return value in (('ubuntu', '24.04'), ('debian', '12'), ('debian', '13')) or (
        name == 'rhel' and re.fullmatch(r'9(?:\.[0-9]+)?', version) is not None)


def system_python():
    # Do not run an operator-writable Conda/venv interpreter as root.
    for name in ('python3.13', 'python3.12', 'python3.11', 'python3'):
        path = Path('/usr/bin')/name
        if path.is_file():
            result = subprocess.run([str(path), '-I', '-c',
                'import sys,venv,ensurepip;sys.exit(not ((3,11)<=sys.version_info[:2]<(3,14)))'], capture_output=True)
            if result.returncode == 0:
                return str(path)
    raise DeploymentError('A system-owned Python 3.11–3.13 with venv/pip is required under /usr/bin.')


def command(args, *, check=True):
    result = subprocess.run([str(arg) for arg in args], text=True, capture_output=True)
    if check and result.returncode:
        raise DeploymentError(f'{args[0]} failed: {result.stderr[-2000:]}')
    return result


def prepare_rhel(mode, proxy='managed', no_packages=False):
    """Use RHEL AppStream; never switch or upgrade an existing database stream."""
    name, version = operating_system()
    if name != 'rhel' or not supported_os((name, version)):
        raise DeploymentError('RHEL preparation requires RHEL 9.')
    needed = ['git', 'ssh', 'ssh-keygen', 'curl', 'tar', 'sha256sum', 'bwrap', 'prlimit', 'tmux']
    packages = ['python3.11', 'python3.11-pip', 'git', 'openssh-clients',
                'ca-certificates', 'tar', 'xz', 'bubblewrap', 'util-linux', 'tmux']
    # curl-minimal on minimal RHEL already supplies curl. Do not replace it.
    if not shutil.which('curl'): packages.append('curl')
    if mode == 'https':
        needed += ['psql', 'pg_dump', 'pg_restore', 'createdb', 'dropdb', 'systemctl', 'runuser', 'getenforce', 'restorecon', 'semanage']
        packages += ['policycoreutils', 'policycoreutils-python-utils']
        if proxy == 'managed': needed.append('caddy')
    missing = [name for name in needed if not shutil.which(name)]
    try: system_python()
    except DeploymentError: missing.append('python3.11')
    if missing and no_packages:
        raise DeploymentError('Missing RHEL prerequisites: '+', '.join(missing)+'. Install them and retry.')
    if missing:
        command(['dnf', 'install', '-y', *packages])
    system_python()
    if mode != 'https': return
    installed = command(['rpm', '-q', '--qf', '%{VERSION}', 'postgresql-server'], check=False)
    data = POSTGRES_DATA
    if installed.returncode:
        if no_packages:
            raise DeploymentError('Install the RHEL PostgreSQL 16 server stream before retrying.')
        if data.exists() and any(data.iterdir()):
            raise DeploymentError('Existing PostgreSQL data found without its server package. Restore its matching packages; it was not changed.')
        command(['dnf', 'module', 'install', '-y', 'postgresql:16/server'])
        major = 16
    else:
        major = int(installed.stdout.split('.')[0])
        if not 15 <= major < 20:
            raise DeploymentError(f'Existing PostgreSQL {major} is unsupported. Upgrade its database separately; the installer will not switch streams or reinitialize data.')
    if (data/'PG_VERSION').is_file() and (data/'PG_VERSION').read_text().strip() != str(major):
        raise DeploymentError('PostgreSQL data and server package versions differ. Complete their database upgrade separately; no initialization or startup was attempted.')
    if not (data/'PG_VERSION').is_file():
        if data.exists() and any(data.iterdir()):
            raise DeploymentError('PostgreSQL data directory is nonempty without PG_VERSION. Refusing to initialize over it.')
        command(['postgresql-setup', '--initdb'])
    command(['systemctl', 'enable', '--now', 'postgresql'])
    if proxy == 'managed' and not shutil.which('caddy'):
        if no_packages: raise DeploymentError('Install Caddy before retrying.')
        print('Installing Caddy from its official @caddy/caddy COPR repository.', flush=True)
        command(['dnf', 'install', '-y', 'dnf-plugins-core'])
        command(['dnf', 'copr', 'enable', '-y', '@caddy/caddy'])
        command(['dnf', 'install', '-y', 'caddy'])
        # The official RHEL package does not enable its default service. Our
        # dedicated papertrail-proxy service owns only this application.


def security_checks(port, proxy):
    if operating_system()[0] != 'rhel': return
    mode = command(['getenforce']).stdout.strip()
    if mode not in ('Enforcing', 'Permissive', 'Disabled'):
        raise DeploymentError('Could not determine SELinux mode.')
    print(f'SELinux: {mode}. The existing mode, policies and firewall rules are preserved.')
    if shutil.which('firewall-cmd') and command(['firewall-cmd', '--state'], check=False).returncode == 0:
        print('firewalld is active. Public HTTPS needs incoming TCP 80/443 in the network-facing zone; the application port stays on loopback.')
    if proxy == 'external':
        print(f'For an existing confined web proxy, its administrator must permit connections to 127.0.0.1:{port} in SELinux (see DEPLOYMENT.md).')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('local', 'https'))
    parser.add_argument('--proxy', choices=('managed', 'external'), default='managed')
    parser.add_argument('--no-system-packages', action='store_true')
    args = parser.parse_args()
    try:
        if os.geteuid() != 0: raise DeploymentError('Run prerequisite preparation through the installer with sudo.')
        prepare_rhel(args.mode, args.proxy, args.no_system_packages)
    except (DeploymentError, OSError, ValueError) as error:
        print('Error: '+str(error), file=sys.stderr)
        sys.exit(1)
