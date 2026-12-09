"""Release compatibility and integrity. Uses only the Python standard library."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 10000


class DeploymentError(RuntimeError):
    pass


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', value):
        raise DeploymentError('Release version must be major.minor.patch without prerelease labels.')
    return tuple(map(int, value.split('.')))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def release_id(manifest):
    return digest(json.dumps({key: value for key, value in manifest.items() if key != 'release_id'}, sort_keys=True, separators=(',', ':')).encode())


def validate_manifest(manifest):
    try:
        if manifest['format'] != 1 or manifest['storage_format'] != 1 or manifest['platform'] != 'linux-x86_64':
            raise ValueError()
        target = version(manifest['version'])
        lower, upper = version(manifest['upgrade_from']['min']), version(manifest['upgrade_from']['max_exclusive'])
        if not lower < upper or target < lower:
            raise ValueError()
        python_bounds = []
        for key in ('min', 'max_exclusive'):
            value = manifest['python'][key]
            if not isinstance(value, str) or not re.fullmatch(r'[0-9]+\.[0-9]+', value):
                raise ValueError()
            python_bounds.append(tuple(map(int, value.split('.'))))
        if not python_bounds[0] < python_bounds[1]:
            raise ValueError()
        pg = manifest['postgresql']
        if any(type(pg[key]) is not int for key in ('min', 'max_exclusive')) or not 15 <= pg['min'] < pg['max_exclusive']:
            raise ValueError()
        if not isinstance(manifest['files'], dict) or not 0 < len(manifest['files']) <= MAX_FILES:
            raise ValueError()
        for name, checksum in manifest['files'].items():
            path = PurePosixPath(name)
            if (not name or path.is_absolute() or '..' in path.parts or str(path) != name
                    or '\\' in name or name == 'manifest.json' or not re.fullmatch('[a-f0-9]{64}', checksum)):
                raise ValueError()
        for required in ('release.json', 'manage.py', 'serve.py', 'requirements.lock.txt',
                         'frontend/dist/index.html', 'deploy/manage.py', 'deploy/release.py'):
            if required not in manifest['files']:
                raise ValueError()
        if manifest['release_id'] != release_id(manifest):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise DeploymentError('Invalid release manifest or checksum.') from None
    return manifest


def compatible(manifest, installed=None):
    validate_manifest(manifest)
    if installed is None:
        return 'install'
    if installed.get('format') != 1 or installed.get('storage_format') != manifest['storage_format']:
        raise DeploymentError('Unsupported installation/storage format. Use the documented migration path.')
    old, new = version(installed['version']), version(manifest['version'])
    if new < old:
        raise DeploymentError('Downgrades are refused. Restore a matching code-and-data backup instead.')
    if old == new:
        if installed['release_id'] != manifest['release_id']:
            raise DeploymentError('This version has different contents. Publish a new patch version; never replace an installed release.')
        return 'unchanged'
    if not version(manifest['upgrade_from']['min']) <= old < version(manifest['upgrade_from']['max_exclusive']):
        raise DeploymentError('Unsupported upgrade jump. Install a compatible intermediate release first.')
    for name, checksum in installed['migrations'].items():
        if manifest['files'].get(name) != checksum:
            raise DeploymentError(f'An existing migration was removed or modified: {name}')
    return 'upgrade'


def inspect_bundle(bundle, destination=None):
    """Validate all bytes before returning. Never extract links or arbitrary paths."""
    with tarfile.open(bundle, 'r:gz') as archive:
        members = archive.getmembers()
        if len(members) > MAX_FILES + 1 or sum(item.size for item in members) > MAX_BYTES:
            raise DeploymentError('Release archive exceeds size/file limits.')
        names = [item.name for item in members]
        if len(set(names)) != len(names) or any(not item.isfile() for item in members):
            raise DeploymentError('Release archives must contain unique regular files only.')
        if 'manifest.json' not in names or archive.getmember('manifest.json').size > 4 * 1024 * 1024:
            raise DeploymentError('Missing or oversized release manifest.')
        try:
            manifest = validate_manifest(json.load(archive.extractfile('manifest.json')))
        except (ValueError, TypeError):
            raise DeploymentError('Invalid release manifest.') from None
        metadata = json.load(archive.extractfile('release.json'))
        if any(manifest.get(key) != value for key, value in metadata.items()):
            raise DeploymentError('Release metadata does not match its manifest.')
        if set(names) != set(manifest['files']) | {'manifest.json'}:
            raise DeploymentError('Archive files do not match the release manifest.')
        for item in members:
            data = archive.extractfile(item).read()
            if item.name != 'manifest.json' and digest(data) != manifest['files'][item.name]:
                raise DeploymentError(f'Release checksum failed: {item.name}')
        if destination is not None:
            destination = Path(destination)
            if destination.exists():
                raise DeploymentError('Release destination already exists; refusing to overwrite.')
            destination.mkdir(parents=True, mode=0o755)
            destination.chmod(0o755)
            for item in members:
                path = destination / item.name
                path.parent.mkdir(parents=True, exist_ok=True)
                # A sudo caller may use umask 077; the service still needs to
                # traverse immutable application directories.
                for folder in path.parents:
                    if folder == destination.parent:
                        break
                    folder.chmod(0o755)
                path.write_bytes(archive.extractfile(item).read())
                path.chmod(0o755 if item.name.endswith('.sh') else 0o644)
    return manifest


def build_bundle(app, frontend, output):
    app, frontend, output = Path(app), Path(frontend), Path(output)
    values = {}
    for folder in ('config', 'workspace', 'deploy'):
        for path in (app / folder).rglob('*.py'):
            if path.is_symlink():
                raise DeploymentError('Release source must not contain symlinks.')
            values[path.relative_to(app).as_posix()] = path.read_bytes()
    for name in ('release.json', 'manage.py', 'serve.py', 'runtime_lock.py', 'mcp_server.py',
                 'requirements.lock.txt', 'requirements.txt', 'latex-setup.sh',
                 'latex-bootstrap.tex', 'latex-bootstrap-revtex.tex', 'DEPLOYMENT.md', 'SECURITY.md',
                 'deploy/runtime-lock.json', 'deploy/python-lock.txt'):
        values[name] = (app / name).read_bytes()
    for path in frontend.rglob('*'):
        if path.is_symlink():
            raise DeploymentError('Frontend build must not contain symlinks.')
        if path.is_file():
            values['frontend/dist/' + path.relative_to(frontend).as_posix()] = path.read_bytes()
    manifest = json.loads(values['release.json'])
    manifest['files'] = {name: digest(data) for name, data in sorted(values.items())}
    manifest['release_id'] = release_id(manifest)
    validate_manifest(manifest)
    values['manifest.json'] = json.dumps(manifest, sort_keys=True, indent=2).encode()
    if output.exists():
        raise DeploymentError('Output already exists; choose a new file or remove the old package explicitly.')
    output.parent.mkdir(parents=True, exist_ok=True)
    import io
    with tarfile.open(output, 'w:gz') as archive:
        for name, data in sorted(values.items()):
            item = tarfile.TarInfo(name)
            item.size, item.mode, item.mtime = len(data), 0o644, 0
            archive.addfile(item, io.BytesIO(data))
    return manifest
