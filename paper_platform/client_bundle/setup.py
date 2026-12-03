#!/usr/bin/env python3
"""Install a copied Papertrail MCP bundle without accessing a package index."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import venv


def verify(root):
    manifest = json.loads((root / 'bundle.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 1:
        raise ValueError('Unsupported bundle format. Copy a complete, freshly built client directory.')
    if manifest['python'] != f'{sys.version_info.major}.{sys.version_info.minor}' or platform.python_implementation() != 'CPython':
        raise ValueError(f'This bundle requires CPython {manifest["python"]}; running {platform.python_version()}. Use the matching Python interpreter or request a bundle for this version.')
    if manifest.get('minimum_glibc'):
        name, version = platform.libc_ver()
        required = tuple(manifest['minimum_glibc'])
        if sys.platform != 'linux' or name != 'glibc' or tuple(map(int, version.split('.')[:2])) < required:
            raise ValueError(f'These wheels require Linux with glibc {".".join(map(str, required))} or later. Request a bundle matching this operating system.')
    for name, expected in manifest['files'].items():
        path = root / name
        if path.is_symlink() or root not in path.resolve().parents or not path.is_file():
            raise ValueError(f'Missing or unsafe bundle file: {name}. Copy the complete directory again.')
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f'Bundle checksum mismatch: {name}. Copy the complete directory again.')
    if not manifest['files'] or not any(name.startswith('wheels/') for name in manifest['files']):
        raise ValueError('This bundle has no dependency wheels. Request a complete bundle for this machine.')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog='Python itself and its venv/ensurepip modules must already be installed. All MCP dependencies come from wheels/; no network download occurs.')
    parser.add_argument('--venv', type=Path, help='New virtual environment directory; default: .venv beside this script.')
    parser.add_argument('--verify-only', action='store_true', help='Check Python version and bundle checksums without creating an environment.')
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    try:
        manifest = verify(root)
        print(f'Bundle verified: Papertrail MCP {manifest["version"]}, Python {manifest["python"]}, {manifest["platform"]}.', flush=True)
        if args.verify_only:
            return 0
        target = (args.venv or root / '.venv').expanduser().absolute()
        if target.is_symlink():
            raise ValueError('Refusing to install through a virtual-environment symlink.')
        marker = target / '.papertrail-client'
        if target.exists() and not marker.is_file():
            raise ValueError('The environment directory already exists and was not created by this installer. Choose a new --venv directory.')
        if not target.exists():
            target.mkdir(parents=True)
            marker.write_text('Papertrail MCP client environment\n', encoding='utf-8')
        venv.EnvBuilder(with_pip=True).create(target)
        python = target / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        env = {key: value for key, value in os.environ.items()
               if not key.startswith('PIP_') and key not in ('PYTHONHOME', 'PYTHONPATH', 'PAPER_API_TOKEN')}
        env['PIP_CONFIG_FILE'] = os.devnull
        subprocess.run([str(python), '-m', 'pip', '--disable-pip-version-check', 'install', '--no-index',
                        '--only-binary=:all:', '--find-links', str(root / 'wheels'), '--require-hashes',
                        '-r', str(root / 'requirements.lock.txt')], env=env, check=True)
        subprocess.run([str(python), '-m', 'pip', 'check'], env=env, check=True)
        subprocess.run([str(python), '-c',
                        "from mcp_server import Service, create_server; create_server(Service('http://127.0.0.1:8766', 'installation-check-only'))"],
                       cwd=root, env=env, check=True)
        print(f'Installed. MCP command: {python}\nMCP argument: {root / "mcp_server.py"}\nRead README.md for credentials, SSH and agent configuration.')
        return 0
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        print(f'Setup failed: {error}\nNo online fallback is used. Check Python/venv support and that the included wheels match this machine.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
