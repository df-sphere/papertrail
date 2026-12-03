#!/usr/bin/env python3
"""Create an scp-ready MCP client with pinned, hashed offline dependency wheels."""
import argparse
from email.parser import Parser
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from mcp_server import VERSION


def wheel_requirements(directory):
    packages = {}
    for wheel in sorted(directory.glob('*.whl')):
        if wheel.is_symlink():
            raise ValueError('Dependency wheels must be regular files, not symlinks.')
        with zipfile.ZipFile(wheel) as archive:
            names = [name for name in archive.namelist() if re.fullmatch(r'[^/]+\.dist-info/METADATA', name)]
            if len(names) != 1:
                raise ValueError(f'Invalid wheel metadata: {wheel.name}')
            metadata = Parser().parsestr(archive.read(names[0]).decode('utf-8'))
        name, version = metadata['Name'], metadata['Version']
        if not name or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name) or not version or not re.fullmatch(r'[A-Za-z0-9.!+_-]+', version):
            raise ValueError(f'Invalid wheel package identity: {wheel.name}')
        key = re.sub(r'[-_.]+', '-', name).lower()
        if key in packages:
            raise ValueError(f'Include exactly one wheel per package: {name}')
        packages[key] = f'{name}=={version} --hash=sha256:{hashlib.sha256(wheel.read_bytes()).hexdigest()}'
    if 'mcp' not in packages:
        raise ValueError('Dependency wheelhouse does not contain the MCP SDK.')
    return '\n'.join(packages[key] for key in sorted(packages)) + '\n'


def minimum_glibc(directory):
    requirements = []
    for wheel in directory.glob('*.whl'):
        versions = [tuple(map(int, pair)) for pair in re.findall(r'manylinux_(\d+)_(\d+)_', wheel.name)]
        for legacy, version in (('manylinux1_', (2, 5)), ('manylinux2010_', (2, 12)), ('manylinux2014_', (2, 17))):
            if legacy in wheel.name:
                versions.append(version)
        if versions:
            requirements.append(min(versions))
    return list(max(requirements)) if requirements else None


def build(output, python_version, platforms=(), wheelhouse=None):
    app = Path(__file__).resolve().parent
    output = output.expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('Output already exists. Choose a new directory; existing copies and credentials are never overwritten.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.mcp-client-build-', dir=output.parent) as temporary:
        root = Path(temporary) / 'client'
        root.mkdir()
        wheels = root / 'wheels'
        wheels.mkdir()
        for name in ('setup.py', 'run.sh', 'README.md'):
            shutil.copyfile(app / 'client_bundle' / name, root / name)
        shutil.copyfile(app / 'mcp_server.py', root / 'mcp_server.py')
        (root / 'run.sh').chmod(0o755)
        if wheelhouse is not None:
            for wheel in sorted(wheelhouse.glob('*.whl')):
                if wheel.is_symlink():
                    raise ValueError('Dependency wheels must be regular files, not symlinks.')
                shutil.copyfile(wheel, wheels / wheel.name)
        else:
            env = {key: value for key, value in os.environ.items() if not key.startswith('PIP_') and key != 'PAPER_API_TOKEN'}
            env['PIP_CONFIG_FILE'] = os.devnull
            command = [sys.executable, '-m', 'pip', '--disable-pip-version-check', '--no-input', '--no-cache-dir',
                       'download', '--index-url', 'https://pypi.org/simple', '--only-binary=:all:',
                       '--python-version', python_version, '--implementation', 'cp',
                       '--dest', str(wheels), '-r', str(app / 'requirements-mcp.lock.txt')]
            for tag in platforms:
                command.extend(['--platform', tag])
            subprocess.run(command, env=env, check=True)
        (root / 'requirements.lock.txt').write_text(wheel_requirements(wheels), encoding='utf-8')
        manifest = {'format': 1, 'version': VERSION, 'python': python_version,
                    'platform': ', '.join(platforms) or f'{sys.platform} {platform.machine()}',
                    'minimum_glibc': minimum_glibc(wheels),
                    'files': {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in sorted(root.rglob('*')) if path.is_file()}}
        (root / 'bundle.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        root.rename(output)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog='Run with a Python that has pip. Downloads public dependency wheels only; never copies a venv, token, configuration, database or paper. Native dependencies must match the destination. Setup on the destination is offline.')
    parser.add_argument('--output', type=Path, required=True, help='New distribution directory to create; must not already exist.')
    parser.add_argument('--python-version', default=f'{sys.version_info.major}.{sys.version_info.minor}', help='Destination CPython major.minor; default: this interpreter.')
    parser.add_argument('--platform', action='append', default=[], help='Destination pip wheel platform tag; repeat for compatible tags. Default: this machine.')
    parser.add_argument('--wheelhouse', type=Path, help='Use an existing directory of dependency wheels without downloading.')
    args = parser.parse_args(argv)
    if not re.fullmatch(r'3\.(?:1[1-9]|[2-9][0-9])', args.python_version):
        parser.error('--python-version must be a CPython major.minor version, at least 3.11 for the pinned dependencies.')
    try:
        manifest = build(args.output, args.python_version, args.platform, args.wheelhouse)
    except (ValueError, OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f'Bundle creation failed: {error}', file=sys.stderr)
        return 1
    print(f'Created {args.output.absolute()} for Python {manifest["python"]} ({manifest["platform"]}).')
    print('Copy the whole directory; run setup.py on the destination. No credentials are included.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
