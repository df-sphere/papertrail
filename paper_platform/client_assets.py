"""Verified public runtime downloads; never distribute or forward provider credentials."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen


def platform_key():
    return f'{sys.platform}-{platform.machine().lower().replace("arm64", "aarch64")}'


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(asset, output):
    if output.exists() and checksum(output) == asset['sha256']:
        return
    if not asset['url'].startswith('https://'):
        raise ValueError('Runtime downloads require HTTPS.')
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name+'.partial')
    try:
        with urlopen(asset['url'], timeout=60) as response, temporary.open('wb') as stream:
            if not response.url.startswith('https://'):
                raise ValueError('Runtime download redirected away from HTTPS.')
            shutil.copyfileobj(response, stream)
        if checksum(temporary) != asset['sha256']:
            raise ValueError('Runtime download checksum mismatch.')
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def provider_binary(root, provider, explicit=None, install=True):
    lock = json.loads((root/'client-runtime-lock.json').read_text())
    version = lock['providers'][provider]
    selected = explicit or shutil.which(provider)
    if selected:
        result = subprocess.run([selected, '--version'], capture_output=True, text=True, timeout=20)
        # Match a version token, not a substring of 0.174.01 or 2.1.1220.
        import re
        if result.returncode == 0 and re.search(r'(?<![\w.])'+re.escape(version)+r'(?![\w.])', result.stdout):
            return str(Path(selected).absolute())
        if explicit:
            raise ValueError(f'--executable must provide the tested {provider} {version}. Update client-runtime-lock.json and validate the protocol before changing supported versions.')
        print(f'Using private tested {provider} {version}; your PATH installation is left unchanged.', file=sys.stderr)
    key = platform_key()
    if key not in lock['platforms']:
        raise ValueError('Unsupported client platform: '+key)
    cache = Path(os.environ.get('PAPER_CLIENT_CACHE') or Path(os.environ.get('XDG_CACHE_HOME', Path.home()/'.cache'))/'papertrail-client').expanduser()
    target = cache/'agents'/provider/version/key
    executable = target/provider
    marker = target/'sha256'
    if executable.is_file() and marker.is_file() and checksum(executable) == marker.read_text().strip():
        return str(executable)
    if not install:
        raise ValueError(f'{provider} {version} is not installed. Run without --no-install to install it privately.')
    import fcntl
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (target/'install.lock').open('a') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix='.install-', dir=target) as directory:
            asset = lock['platforms'][key][provider]
            bundled = root/'agents'/provider
            source = Path(directory)/'download'
            if bundled.exists():
                if checksum(bundled) != asset['sha256']:
                    raise ValueError('Bundled provider checksum mismatch.')
                source = bundled
            else:
                print(f'Downloading verified {provider} {version}…', file=sys.stderr, flush=True)
                download(asset, source)
            binary = Path(directory)/provider
            if 'member' in asset:
                with tarfile.open(source) as archive:
                    member = archive.getmember(asset['member'])
                    if not member.isfile():
                        raise ValueError('Provider archive does not contain a regular executable.')
                    with archive.extractfile(member) as stream, binary.open('wb') as output:
                        shutil.copyfileobj(stream, output)
            else:
                shutil.copyfile(source, binary)
            binary.chmod(0o700)
            identity = checksum(binary)
            os.replace(binary, executable)
            marker.write_text(identity+'\n')
            marker.chmod(0o600)
    return str(executable)
