"""Select storage before downloads; run with the existing system Python 3.9+."""
import json
import os
from pathlib import Path
import sys
import uuid
import shutil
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


def launch():
    action=sys.argv[1];args=sys.argv[2:]
    state=read_json(APP/'.runtime/launcher/installation.json')
    pending=read_json(APP/'.runtime/launcher/destination.json')
    requested=argument(args,'--install-dir')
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
            raise DeploymentError('Resume the interrupted installation in '+pending['install_dir']+'. Its files were preserved.')
        layout=Layout(root)
        if action=='install':
            if state and state.get('layout')==2:layout.check()
            else:
                pending=pending or {'install_dir':str(layout.root),'reservation_id':uuid.uuid4().hex}
                existing=layout.root
                while not existing.exists():existing=existing.parent
                observed=mount_info(existing)
                identity={key:observed[key] for key in ('target','source','fstype')}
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
