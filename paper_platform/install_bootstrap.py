"""Select storage before downloads; run with the existing system Python 3.9+."""
import json
import os
from pathlib import Path
import sys
import uuid
import shutil
import socket
import subprocess

from deploy.release import DeploymentError
from deploy.storage import Layout, read_json, atomic_json, operation_lock, mount_info
from deploy.private_runtime import python

APP=Path(__file__).resolve().parent


def argument(args,name):
    for index,value in enumerate(args):
        if value==name:
            if index+1==len(args):raise DeploymentError(name+' requires a value.')
            return args[index+1]
        if value.startswith(name+'='):return value.split('=',1)[1]
    return None


def mount_identity(path):
    # lstat distinguishes a missing directory from permission/I/O errors and
    # dangling symlinks. None of those errors is evidence of an unused path.
    while True:
        try:
            path.lstat()
            break
        except FileNotFoundError:
            path=path.parent
    observed=mount_info(path)
    return {key:observed[key] for key in ('target','source','fstype')}


def require_unused_destination(layout, pending=None):
    """Reset only a setup choice, never an installation or its recovery journal."""
    if pending:
        if pending.get('reserved'):
            raise DeploymentError('Installation files were already created in '+pending['install_dir']+
                                  '. Resume that installation; --fresh does not erase existing work.')
        if pending.get('host',socket.getfqdn())!=socket.getfqdn():
            raise DeploymentError('The saved destination belongs to another host. Resume setup there.')
        if str(layout.root)!=pending['install_dir']:
            raise DeploymentError('The saved destination path changed. Restore it before retrying.')
        if not pending.get('mount') or pending['mount']!=mount_identity(layout.root):
            raise DeploymentError('The saved installation mount changed or cannot be verified. '
                                  'Restore it before retrying; --fresh cannot bypass this check.')
    try:
        layout.root.lstat()
    except FileNotFoundError:
        return
    if not layout.root.is_dir() or any(layout.root.iterdir()):
        raise DeploymentError('Destination contains existing files: '+str(layout.root)+
                              '. Resume the installation there; --fresh only resets setup '
                              'before installation files exist. Nothing was removed.')


def launch():
    action=sys.argv[1];args=sys.argv[2:]
    fresh='--fresh' in args
    if fresh:
        if action!='install':
            raise DeploymentError('--fresh is an install.sh option, not a run.sh option.')
        args=[value for value in args if value!='--fresh']
    state=read_json(APP/'.runtime/launcher/installation.json')
    pending=read_json(APP/'.runtime/launcher/destination.json')
    requested=argument(args,'--install-dir')
    if fresh:
        if state or (APP/'.runtime/launcher/installing.json').exists():
            raise DeploymentError('--fresh cannot reset an installed site or a legacy installation in progress. '
                                  'Resume its existing setup; all data was preserved.')
        if not requested:
            raise DeploymentError('--fresh requires --install-dir PATH. Choose a new or empty directory.')
        if pending:
            require_unused_destination(Layout(pending['install_dir']),pending)
        require_unused_destination(Layout(requested))
        pending=None
    portable=bool(requested or (state or {}).get('layout')==2 or (pending or {}).get('install_dir'))
    if action=='install' and not state and not portable:
        default=str(APP/'.runtime/installation')
        requested=(input('Installation directory ['+default+']: ').strip() or default) if sys.stdin.isatty() else default
        args+=['--install-dir',requested];portable=True
    if portable:
        if action=='run' and not state:
            raise DeploymentError('Installation is incomplete. Rerun ./install.sh using the same source revision.')
        if state and state.get('layout')!=2:
            raise DeploymentError('This checkout belongs to a legacy installation. Use a separate clone for a fresh private installation; its existing data is not moved or removed.')
        root=requested or (state or pending)['install_dir']
        if pending and Path(root).expanduser().resolve()!=Path(pending['install_dir']):
            if action!='install' or state:
                raise DeploymentError('Resume the interrupted installation in '+pending['install_dir']+'. Its files were preserved.')
            require_unused_destination(Layout(pending['install_dir']),pending)
            require_unused_destination(Layout(root))
            print('The previous destination was unused; starting setup in '+str(Path(root).expanduser().resolve())+'.',flush=True)
            pending=None
        layout=Layout(root)
        if action=='install':
            if state and state.get('layout')==2:layout.check()
            else:
                pending=pending or {'install_dir':str(layout.root),'reservation_id':uuid.uuid4().hex,
                                    'host':socket.getfqdn()}
                if pending.get('host',socket.getfqdn())!=socket.getfqdn():
                    raise DeploymentError('The saved destination belongs to another host. Resume setup there.')
                if pending.get('reserved'):
                    layout.check()
                identity=mount_identity(layout.root)
                if pending.get('mount') and pending['mount']!=identity:
                    raise DeploymentError('The interrupted installation mount changed or disappeared. Restore it before retrying; no replacement data was created.')
                pending['mount']=identity
                selected=dict(pending.get('options',{}))
                for flag in ('--mode','--domain','--port','--proxy'):
                    value=argument(args,flag)
                    if value is not None and flag in selected and selected[flag]!=value:
                        raise DeploymentError('Resume the interrupted installation with its saved '+flag+' '+selected[flag]+'.')
                    if value is not None:selected[flag]=value
                    elif flag in selected:args.extend([flag,selected[flag]])
                pending['options']=selected
                atomic_json(APP/'.runtime/launcher/destination.json',pending)
                layout.reserve(pending.get('reservation_id'))
                pending['reserved']=True
                atomic_json(APP/'.runtime/launcher/destination.json',pending)
        else:layout.check()
        with layout.lock():interpreter=python(layout)
        os.execve(str(interpreter),[str(interpreter),str(APP/'setup_cli.py'),action,*args],layout.environment())
    else:
        if sys.version_info[:2]<(3,11):
            for name in ('python3.13','python3.12','python3.11'):
                candidate=shutil.which(name)
                if candidate and subprocess.run([candidate,'-c','import sys; sys.exit(not ((3,11)<=sys.version_info[:2]<(3,14)))'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0:
                    os.execv(candidate,[candidate,str(APP/'setup_cli.py'),action,*args])
            raise DeploymentError('Legacy installations need Python 3.11+; use their existing virtual environment.')
        os.execv(sys.executable,[sys.executable,str(APP/'setup_cli.py'),action,*args])


def main():
    # Serialize first-run destination selection and ownership reservation. The
    # descriptor closes on exec; setup_cli then takes the destination lifecycle lock.
    folder=APP/'.runtime/launcher'
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    with operation_lock(folder/'bootstrap.lock'):launch()


if __name__=='__main__':
    try:main()
    except (DeploymentError,OSError,ValueError,EOFError) as error:
        print('Error: '+str(error),file=sys.stderr);sys.exit(1)
    except KeyboardInterrupt:
        print('\nInterrupted. Rerun the same command to resume.',file=sys.stderr);sys.exit(130)
