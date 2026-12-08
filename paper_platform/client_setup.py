"""Install the isolated client dependencies, then replace this process with the worker."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import venv


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_bundle(root):
    manifest_path = root/'client-bundle.json'
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_text())
    if manifest.get('format') != 1:
        raise ValueError('Unsupported client bundle format.')
    machine = platform.machine().lower().replace('arm64', 'aarch64')
    if manifest['platform'] != f'{sys.platform}-{machine}':
        raise ValueError('This bundle does not match this operating system/architecture.')
    if manifest.get('minimum_glibc') and sys.platform == 'linux':
        name, version = platform.libc_ver()
        if name != 'glibc' or tuple(map(int, version.split('.')[:2])) < tuple(manifest['minimum_glibc']):
            raise ValueError('This client requires glibc '+'.'.join(map(str, manifest['minimum_glibc']))+' or newer.')
    for name, expected in manifest['files'].items():
        path = root/name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('Invalid bundle file: '+name)
        if digest(path) != expected:
            raise ValueError('Client bundle checksum mismatch: '+name)
    expected_files = set(manifest['files']) | {'client-bundle.json'}
    actual = {str(path.relative_to(root)) for path in root.rglob('*') if path.is_file()}
    if actual != expected_files:
        raise ValueError('Unexpected files in client bundle. Keep working files and tokens outside the extracted client.')
    return manifest


def setup(root):
    manifest = verify_bundle(root)
    requirements = root/('requirements.lock.txt' if manifest else 'requirements-mcp.lock.txt')
    identity = hashlib.sha256((digest(requirements) + str(sys.version_info[:3]) +
                              (digest(root/'client-bundle.json') if manifest else 'source')).encode()).hexdigest()[:24]
    cache = Path(os.environ.get('PAPER_CLIENT_CACHE') or Path(os.environ.get('XDG_CACHE_HOME', Path.home()/'.cache'))/'papertrail-client').expanduser()
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    environment = cache/('environment-'+identity)
    with (cache/('environment-'+identity+'.lock')).open('a') as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (environment/'.ready').is_file():
            print('Preparing private client dependencies…', file=sys.stderr, flush=True)
            venv.EnvBuilder(with_pip=True).create(environment)
            env = {k:v for k,v in os.environ.items() if not k.startswith(('PIP_', 'PYTHON', 'PAPER_'))}
            env['PIP_CONFIG_FILE'] = os.devnull
            command = [str(environment/'bin/python'), '-I', '-m', 'pip', '--disable-pip-version-check',
                       '--no-input', 'install', '--only-binary=:all:', '-r', str(requirements)]
            if manifest:
                command += ['--no-index', '--require-hashes', '--find-links', str(root/'wheels')]
            else:
                command += ['--index-url', 'https://pypi.org/simple']
            subprocess.run(command, env=env, check=True)
            subprocess.run([str(environment/'bin/python'), '-I', '-m', 'pip', 'check'], env=env, check=True)
            (environment/'.ready').write_text(identity)
    return environment/'bin/python'


if __name__ == '__main__':
    try:
        root = Path(__file__).resolve().parent
        python = setup(root)
        # -E ignores ambient PYTHONPATH/PYTHONHOME while retaining our script imports.
        os.environ.pop('PYTHONPATH', None)
        os.environ.pop('PYTHONHOME', None)
        os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
        os.execv(str(python), [str(python), '-E', '-B', str(root/'client_launch.py'), *sys.argv[1:]])
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'Client setup failed: {error}', file=sys.stderr)
        sys.exit(1)
