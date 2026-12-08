#!/usr/bin/env python3
"""Build a portable dedicated agent client with pinned Python, wheels and provider binaries."""
import argparse
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from build_mcp_client import wheel_requirements, minimum_glibc
from client_assets import checksum, download, platform_key
from mcp_server import VERSION

FILES = ('agent_worker.py', 'worker_sessions.py', 'worker_runtimes.py', 'worker_permissions.py',
         'mcp_server.py', 'client_protocol.py', 'client_assets.py', 'client_launch.py',
         'client_setup.py', 'client_bootstrap.sh', 'client-help.txt',
         'client-runtime-lock.json', 'client-python-lock.tsv')


def wheel_platforms(key):
    system, arch = key.split('-')
    if system == 'linux':
        return [f'manylinux_{version}_{arch}' for version in ('2_34', '2_28', '2_17')] + [f'manylinux2014_{arch}']
    arch = 'arm64' if arch == 'aarch64' else arch
    return [f'macosx_{version}_{cpu}' for version in ('13_0', '12_0', '11_0', '10_15', '10_14', '10_13', '10_12', '10_9')
            for cpu in (arch, 'universal2')]


def build(output, target, providers=('codex', 'claude'), wheelhouse=None, cache=None):
    app = Path(__file__).resolve().parent
    output = output.expanduser().absolute()
    if output.exists():
        raise ValueError('Output already exists. Release archives are immutable; choose a new output.')
    lock = json.loads((app/'client-runtime-lock.json').read_text())
    if target not in lock['platforms']:
        raise ValueError('Unsupported target: '+target)
    cache = cache or app/'.runtime'/'client-downloads'
    cache.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.agent-client-', dir=output.parent) as tmp:
        root = Path(tmp)/f'papertrail-client-{VERSION}-{target}'
        root.mkdir()
        for name in FILES:
            shutil.copyfile(app/name, root/name)
        shutil.copyfile(app.parent/'client_agent.sh', root/'client_agent.sh')
        (root/'client_agent.sh').chmod(0o755)
        shutil.copyfile(app/'agent_client_README.md', root/'README.md')
        (root/'bundle-platform.txt').write_text(target+'\n')
        wheels = root/'wheels'; wheels.mkdir()
        if wheelhouse:
            for wheel in wheelhouse.glob('*.whl'):
                if wheel.is_symlink():
                    raise ValueError('Wheelhouse must contain regular files.')
                shutil.copyfile(wheel, wheels/wheel.name)
        else:
            env = {k:v for k,v in os.environ.items() if not k.startswith(('PIP_', 'PAPER_', 'PYTHON'))}
            env['PIP_CONFIG_FILE'] = os.devnull
            command = [sys.executable, '-m', 'pip', '--disable-pip-version-check', '--no-input', 'download',
                       '--index-url', 'https://pypi.org/simple', '--only-binary=:all:', '--python-version', '3.13',
                       '--implementation', 'cp', '--abi', 'cp313', '--dest', str(wheels),
                       '-r', str(app/'requirements-mcp.lock.txt')]
            for tag in wheel_platforms(target):
                command += ['--platform', tag]
            subprocess.run(command, env=env, check=True)
        requirements = wheel_requirements(wheels)
        def pins(lines):
            return {re.sub(r'[-_.]+', '-', line.split('==')[0]).lower():line.split('==')[1].split()[0]
                    for line in lines.splitlines() if line.strip() and not line.startswith('#')}
        if pins(requirements) != pins((app/'requirements-mcp.lock.txt').read_text()):
            raise ValueError('Wheelhouse packages do not exactly match requirements-mcp.lock.txt.')
        (root/'requirements.lock.txt').write_text(requirements)
        assets = lock['platforms'][target]
        for name in ('python', *providers):
            asset = assets[name]
            cached = cache/asset['sha256']
            print(f'Preparing {name} for {target}…', flush=True)
            download(asset, cached)
            destination = root/'python-runtime.tar.gz' if name == 'python' else root/'agents'/name
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Verified cache files are immutable inputs. Avoid a second large
            # copy while building on quota-limited shared home directories.
            try:
                os.link(cached, destination)
            except OSError:
                shutil.copyfile(cached, destination)
        manifest = {'format': 1, 'version': VERSION, 'worker_protocol': 1, 'platform': target,
                    'python': lock['python_version'], 'providers': {p:lock['providers'][p] for p in providers},
                    'minimum_glibc': minimum_glibc(wheels),
                    'files': {str(path.relative_to(root)):checksum(path) for path in sorted(root.rglob('*')) if path.is_file()}}
        (root/'client-bundle.json').write_text(json.dumps(manifest, indent=2)+'\n')
        archive = Path(tmp)/'client.tar.gz'
        with tarfile.open(archive, 'w:gz', compresslevel=1) as bundle:
            bundle.add(root, arcname=root.name)
        os.replace(archive, output)
        output.with_name(output.name+'.sha256').write_text(checksum(output)+'  '+output.name+'\n')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='Public verified assets only. Never copies tokens, native sessions, user configuration, databases or research files. Build each OS/architecture separately; validate on that target before claiming support.')
    parser.add_argument('--output', type=Path, required=True, help='New .tar.gz archive; refuses to overwrite.')
    parser.add_argument('--platform', default=platform_key(), choices=('linux-x86_64', 'linux-aarch64', 'darwin-aarch64'))
    parser.add_argument('--providers', choices=('both','codex','claude','none'), default='both', help='Include official provider downloads for offline installation; default: both. Omitted providers download on first use.')
    parser.add_argument('--wheelhouse', type=Path, help='Offline wheels for this target (all pinned requirements).')
    parser.add_argument('--cache', type=Path, help='Verified public download cache.')
    args = parser.parse_args()
    providers = ('codex', 'claude') if args.providers == 'both' else (() if args.providers == 'none' else (args.providers,))
    try:
        manifest = build(args.output, args.platform, providers, args.wheelhouse, args.cache)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'Client build failed: {error}', file=sys.stderr)
        return 1
    print(f'Created {args.output}: {manifest["version"]}, {manifest["platform"]}; no credentials included.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
