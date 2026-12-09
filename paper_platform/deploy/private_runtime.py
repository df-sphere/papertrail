"""Pinned private runtimes. Downloads and extraction never use the root filesystem."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import tarfile
from urllib.request import urlopen

from .release import DeploymentError
from .storage import atomic_json, read_json


LOCK = Path(__file__).with_name('runtime-lock.json')


def pins():
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise DeploymentError('Private website runtimes currently support Linux x86_64.')
    libc, value=platform.libc_ver()
    if libc!='glibc' or tuple(int(n) for n in value.split('.')[:2])<(2,34):
        raise DeploymentError('Private runtimes require glibc 2.34+ (RHEL 9, Ubuntu 24.04 or Debian 12/13).')
    return json.loads(LOCK.read_text())


def checksum(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def download(layout, spec):
    target=layout.downloads/spec['sha256']
    if target.is_symlink(): raise DeploymentError('Unsafe runtime download path.')
    if target.is_file() and checksum(target)==spec['sha256']: return target
    partial=target.with_suffix('.partial')
    partial.unlink(missing_ok=True)
    try:
        if not spec['url'].startswith('https://'): raise DeploymentError('Runtime downloads require HTTPS.')
        with urlopen(spec['url'],timeout=60) as response, partial.open('xb') as output:
            total=0
            while True:
                block=response.read(1024*1024)
                if not block:break
                total+=len(block)
                if total>1024*1024*1024:raise DeploymentError('Runtime download exceeds size limit.')
                output.write(block)
            output.flush();os.fsync(output.fileno())
        if checksum(partial)!=spec['sha256']: raise DeploymentError('Runtime checksum failed; no package was executed.')
        partial.replace(target)
    finally:partial.unlink(missing_ok=True)
    return target


def unpack(archive,destination):
    """Write regular files before links, checking every target; works on Python 3.9."""
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tarfile.open(archive) as source:
        members=source.getmembers()
        if len(members)>50000 or sum(m.size for m in members)>2*1024**3:
            raise DeploymentError('Runtime archive exceeds limits.')
        names=set()
        for member in members:
            p=PurePosixPath(member.name)
            if p.is_absolute() or '..' in p.parts or '\\' in member.name or member.name in names or not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                raise DeploymentError('Unsafe runtime archive member.')
            names.add(member.name)
        for member in members:
            if member.issym() or member.islnk():continue
            path=destination/member.name
            path.parent.mkdir(parents=True,exist_ok=True)
            if member.isdir():path.mkdir(exist_ok=True)
            else:
                with source.extractfile(member) as stream,path.open('xb') as out:shutil.copyfileobj(stream,out)
                path.chmod(member.mode & 0o755)
        for member in members:
            if not (member.issym() or member.islnk()):continue
            path=destination/member.name
            target=(path.parent/member.linkname if member.issym() else destination/member.linkname).resolve()
            if not target.is_relative_to(destination.resolve()):raise DeploymentError('Runtime link escapes destination.')
            path.parent.mkdir(parents=True,exist_ok=True)
            if member.issym():path.symlink_to(member.linkname)
            else:os.link(target,path)
        # Symlink chains must also stay within the runtime after all links exist.
        for member in members:
            if member.issym() and not (destination/member.name).resolve().is_relative_to(destination.resolve()):
                raise DeploymentError('Runtime link chain escapes destination.')


def command(args,layout):
    result=subprocess.run([str(x) for x in args],env=layout.environment(),text=True,pass_fds=layout.lock_fds)
    if result.returncode:raise DeploymentError('Private runtime command failed; rerun the same installation to retry.')


def tool(layout,name,spec,executable,archive=True):
    path=layout.tools/(name+'-'+spec['sha256'][:16])
    ready=read_json(path/'.ready.json')
    if ready=={'sha256':spec['sha256']} and (path/executable).is_file():return path/executable
    records=read_json(layout.control/'artifacts.json') or {}
    key=path.relative_to(layout.root).as_posix()
    if path.exists():
        if records.get(key,{}).get('complete'):
            raise DeploymentError('A completed private runtime was modified. Restore it from a trusted copy: '+str(path))
        layout.remove_partial(path)
    layout.artifact(path)
    file=download(layout,spec)
    if archive:unpack(file,path)
    else:
        path.mkdir(mode=0o700)
        shutil.copyfile(file,path/executable);(path/executable).chmod(0o755)
    if not (path/executable).is_file():raise DeploymentError('Runtime executable missing from verified archive.')
    command([path/executable,'version' if name=='caddy' else '--version'],layout)
    atomic_json(path/'.ready.json',{'sha256':spec['sha256']})
    layout.artifact(path,complete=True)
    return path/executable


def python(layout):
    return tool(layout,'python',pins()['python'],'python/bin/python3')


def caddy(layout):
    return tool(layout,'caddy',pins()['caddy'],'caddy')


def postgres(layout):
    spec=pins()['postgresql']
    identity=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()
    path=layout.tools/('postgresql-'+identity[:16])
    if read_json(path/'.ready.json')=={'identity':identity} and (path/'bin/postgres').is_file():return path/'bin'
    if path.exists():layout.remove_partial(path)
    layout.artifact(path)
    mamba=tool(layout,'micromamba',pins()['micromamba'],'micromamba',archive=False)
    # Explicit files avoid solver changes. Download and verify every package here;
    # micromamba installs only these local files and never resolves extra packages.
    packages=[]
    package_dir=layout.cache/'postgresql-packages';package_dir.mkdir(exist_ok=True)
    for item in spec['packages']:
        file=download(layout,item)
        named=package_dir/Path(item['url']).name
        if named.is_symlink():raise DeploymentError('Unsafe PostgreSQL package path.')
        if not named.exists() or checksum(named)!=item['sha256']:
            shutil.copyfile(file,named)
        packages.append(named.as_uri()+'#'+item['sha256'])
    explicit=layout.control/'postgresql-explicit.txt'
    explicit.write_text('@EXPLICIT\n'+'\n'.join(packages)+'\n')
    command([mamba,'--no-rc','create','--offline','--yes','--prefix',path,'--file',explicit],layout)
    command([path/'bin/postgres','--version'],layout)
    atomic_json(path/'.ready.json',{'identity':identity})
    layout.artifact(path,complete=True)
    return path/'bin'
