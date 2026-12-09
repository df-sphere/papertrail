"""Private installation lifecycle. Never run this manager as root.

Only static systemd unit registration and service operations use sudo. All code,
dependency installers, database tools and migrations run as the installing user.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time

from .release import DeploymentError, inspect_bundle, compatible, digest
from .storage import Layout, atomic_json, read_json, directory_fd
from . import private_runtime
from .portable_services import unit
from .manage import domain_name, ready, password_prompt
from .network import check_port, port_number
from .templates import caddyfile, nginx_snippet


def execute(layout, args, *, capture=False, input=None, env=None, check=True, retain_lock=True):
    result=subprocess.run([str(x) for x in args], env=env or layout.environment(),
                          text=True, input=input, stdout=subprocess.PIPE if capture else None,
                          pass_fds=layout.lock_fds if retain_lock else ())
    if check and result.returncode:
        raise DeploymentError(f'{Path(str(args[0])).name} failed (exit {result.returncode}). Rerun the same command after correcting the error above.')
    return result.stdout.strip() if capture else result


def prerequisites(mode, proxy):
    private_runtime.pins()
    names=['git','ssh','ssh-keygen','curl','tar','sha256sum','findmnt','bwrap','prlimit']
    names+=['tmux'] if mode=='local' else ['sudo','systemctl']
    if mode=='https' and proxy=='managed':names.append('ss')
    missing=[name for name in names if not shutil.which(name)]
    for name in ('bwrap','prlimit'):
        if not Path('/usr/bin',name).is_file() and name not in missing:missing.append('/usr/bin/'+name)
    if mode=='https' and not Path('/usr/bin/env').is_file():missing.append('/usr/bin/env')
    if missing:
        raise DeploymentError('Missing existing OS prerequisites: '+', '.join(missing)+'. Ask your administrator to supply these small tools. No system packages were installed.')
    if mode=='https' and not Path('/run/systemd/system').exists():
        raise DeploymentError('Public HTTPS installation requires a running systemd system manager.')


def public_ports():
    # A regular user cannot bind privileged ports on many hosts. Read the kernel's
    # listener table instead; this never claims a public port or stops its owner.
    for port in (80,443):
        result=subprocess.run(['ss','-H','-ltn','sport = :'+str(port)],text=True,capture_output=True)
        if result.returncode:raise DeploymentError('Cannot inspect public ports; check that ss is available.')
        if result.stdout.strip():
            raise DeploymentError(f'Public port {port} is occupied. Choose --proxy external or free it explicitly; its owner was not stopped.')


def artifact_directory(layout, path):
    if path.exists():layout.remove_partial(path)
    layout.artifact(path)
    return path


def verify_release(path, manifest):
    for name, expected in manifest['files'].items():
        file=path/name
        if file.is_symlink() or not file.is_file() or digest(file.read_bytes())!=expected:
            raise DeploymentError('Completed release differs from its recorded contents: '+name+'. Nothing was removed.')


def prepare_release(layout, bundle, manifest):
    path=layout.releases/(manifest['version']+'-'+manifest['release_id'][:16])
    marker=read_json(path/'.ready.json')
    if marker=={'release_id':manifest['release_id']}:
        verify_release(path,manifest)
        if not (path/'.venv/bin/python').is_file():raise DeploymentError('Completed release environment is missing.')
        layout.artifact(path,complete=True)
        return path
    artifact_directory(layout,path)
    inspect_bundle(bundle,path)
    interpreter=private_runtime.python(layout)
    execute(layout,[interpreter,'-m','venv',path/'.venv'])
    execute(layout,[path/'.venv/bin/python','-m','pip','install','--disable-pip-version-check','--no-input','--require-hashes','-r',path/'deploy/python-lock.txt'])
    shutil.copyfile(bundle,path/'source.tar.gz')
    atomic_json(path/'.ready.json',{'release_id':manifest['release_id']})
    layout.artifact(path,complete=True)
    return path


def prepare_latex(layout, release):
    recipe=digest(b''.join((release/name).read_bytes() for name in ('latex-setup.sh','latex-bootstrap.tex','latex-bootstrap-revtex.tex')))
    path=layout.tools/('latex-'+recipe[:16])
    if read_json(path/'.ready.json')!={'recipe':recipe}:
        artifact_directory(layout,path)
        execute(layout,['bash',release/'latex-setup.sh'],env=dict(layout.environment(),PAPER_LATEX_ROOT=str(path)))
        (path/'compile.lock').touch(mode=0o600)
        atomic_json(path/'.ready.json',{'recipe':recipe})
        layout.artifact(path,complete=True)
    return path


def settings_for(layout,args,saved):
    def ask(prompt,default=''):
        if not sys.stdin.isatty():raise DeploymentError('Specify '+prompt+' using the documented flags for unattended setup.')
        return input(prompt).strip() or default
    mode=args.mode or saved.get('mode')
    if not mode:
        choice=ask('Installation: [1] local / SSH tunnel, [2] public HTTPS [1]: ','1')
        if choice not in ('1','2'):raise DeploymentError('Choose 1 or 2.')
        mode={'1':'local','2':'https'}[choice]
    port=args.port or saved.get('port')
    if port is None:
        default=8766 if mode=='local' else 8765
        port=port_number(ask(f'Local application port [{default}]: ',str(default))) if sys.stdin.isatty() else default
    if mode=='https':
        domain=domain_name(args.domain or saved.get('domain') or ask('Public hostname: '))
        proxy=args.proxy or saved.get('proxy')
        if not proxy:
            choice=ask('HTTPS: [1] Papertrail manages 80/443, [2] existing proxy owns 443 [1]: ','1') if sys.stdin.isatty() else '1'
            if choice not in ('1','2'):raise DeploymentError('Choose 1 or 2.')
            proxy={'1':'managed','2':'external'}[choice]
    else:
        if args.domain or args.proxy:raise DeploymentError('--domain and --proxy require --mode https.')
        domain='localhost';proxy='external'
    result={'mode':mode,'port':port,'domain':domain,'proxy':proxy}
    for key,value in result.items():
        if key in saved and saved[key]!=value:
            raise DeploymentError('The saved '+key+' is preserved. Resume with its original settings; use run.sh --set-port after installation to change ports.')
    layout.check(mode)
    return result


def manage(layout,settings,*args,**kwargs):
    release=Path(settings['release'])
    env=dict(layout.environment(),PAPER_CONFIG_FILE=str(layout.config/'app.json'),PYTHONDONTWRITEBYTECODE='1')
    return execute(layout,[release/'.venv/bin/python',release/'manage.py',*args],env=env,**kwargs)


def service(layout,action,component,check=True):
    # sudo gets its normal user home/environment, never private package hooks.
    result=subprocess.run(['sudo','--','systemctl',action,layout.name+'-'+component+'.service'])
    if check and result.returncode:raise DeploymentError('Could not '+action+' Papertrail '+component+'. Correct the systemd error and rerun.')
    return result.returncode==0


def active(layout,settings,component='application'):
    args=['systemctl','is-active','--quiet',layout.name+'-'+component+'.service'] if settings['mode']=='https' else ['tmux','has-session','-t','='+layout.name]
    return subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0


def register(layout,settings):
    # The system manager builds bind mounts before entering the service account.
    # Check its traversal access without broadening any directory permissions.
    required=[layout.marker,layout.runtime,layout.database,layout.config/'app.json',
              Path(settings['latex'])/'compile.lock']
    probe=subprocess.run(['sudo','--','stat','--printf=','--',*[str(path) for path in required]],capture_output=True,text=True)
    if probe.returncode:
        raise DeploymentError('Systemd cannot access required installation paths. On root-squashed NFS, the storage administrator may need to permit traversal through parent directories outside the selected installation. No additional permissions were changed; correct the access and rerun the installer.')
    for component in ('application','database','proxy'):
        (layout.logs/component).mkdir(exist_ok=True,mode=0o700)
        (layout.temp/component).mkdir(exist_ok=True,mode=0o700)
        if component=='proxy' and settings['proxy']!='managed':continue
        contents=unit(layout,settings,component)
        source=layout.control/(component+'.service')
        source.write_text(contents);source.chmod(0o600)
        # Pass static text through stdin: root-squashed NFS may deny root reads
        # of the operator's private files. No user-owned code runs as root.
        result=subprocess.run(['sudo','--','install','-o','root','-g','root','-m','0644','/dev/stdin','/etc/systemd/system/'+layout.name+'-'+component+'.service'],
                              input=contents,text=True)
        if result.returncode:raise DeploymentError('Service registration failed. Rerun the installer; prepared files and data are preserved.')
    if subprocess.run(['sudo','--','systemctl','daemon-reload']).returncode:
        raise DeploymentError('systemd reload failed. Rerun the same installer.')


def init_database(layout,settings):
    credentials=read_json(layout.control/'database.json')
    if layout.database.exists():
        cluster=read_json(layout.database/'.papertrail-cluster.json')
        if not credentials or not (layout.database/'PG_VERSION').is_file() or cluster!={'installation_id':layout.check()['id']}:
            raise DeploymentError('Unrecognized or incomplete database at '+str(layout.database)+'. It was preserved for manual recovery.')
        if (layout.database/'PG_VERSION').read_text().strip()!='16':
            raise DeploymentError('Database major version differs; an explicit PostgreSQL migration is required.')
        return
    if not credentials:
        credentials={'password':secrets.token_urlsafe(48)}
        atomic_json(layout.control/'database.json',credentials)
    path=artifact_directory(layout,layout.temp/'database-initialization')
    password_file=layout.control/'init-password'
    try:
        password_file.touch(mode=0o600);password_file.write_text(credentials['password']+'\n')
        execute(layout,[Path(settings['postgres'])/'initdb','-D',path,'--username=papertrail_admin','--pwfile='+str(password_file),
                        '--auth=scram-sha-256','--data-checksums','--encoding=UTF8','--locale=C'])
        with (path/'postgresql.conf').open('a') as stream:
            stream.write("\nlisten_addresses = ''\nfsync = on\nsynchronous_commit = on\nfull_page_writes = on\npassword_encryption = 'scram-sha-256'\n")
            stream.flush();os.fsync(stream.fileno())
        atomic_json(path/'.papertrail-cluster.json',{'installation_id':layout.check()['id']})
        # initdb fsyncs its data; the destination only exists after a complete init.
        path.rename(layout.database)
        with directory_fd(layout.root) as fd:os.fsync(fd)
    finally:password_file.unlink(missing_ok=True)


def database_sql(layout,settings,sql,**kwargs):
    env=dict(layout.environment(),PGHOST=str(layout.socket),PGPORT='5432',PGUSER='papertrail_admin',PGDATABASE='postgres',
             PGPASSWORD=read_json(layout.control/'database.json')['password'],PGSSLMODE='disable',PGCONNECT_TIMEOUT='5')
    return execute(layout,[Path(settings['postgres'])/'psql','-X','--no-password','-v','ON_ERROR_STOP=1','-At'],input=sql,env=env,**kwargs)


def provision_database(layout,settings):
    for _ in range(30):
        result=execute(layout,[Path(settings['postgres'])/'pg_isready','-h',layout.socket,'-p','5432'],capture=True,check=False)
        if 'accepting connections' in result:break
        time.sleep(1)
    else:raise DeploymentError('Private PostgreSQL did not become ready. See '+str(layout.logs/'database/service.log'))
    password=read_json(layout.config/'app.json')['PGPASSWORD']
    # Password is random URL-safe text; passed via stdin, never argv or logs.
    if not all(c.isalnum() or c in '_-' for c in password):raise DeploymentError('Invalid stored database credential.')
    database_sql(layout,settings,"SELECT 'CREATE ROLE papertrail LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='papertrail') \\gexec\n"
                 "ALTER ROLE papertrail PASSWORD '"+password+"';\n"
                 "SELECT 'CREATE DATABASE papertrail OWNER papertrail' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='papertrail') \\gexec\n")


def write_config(layout,settings,latex):
    path=layout.config/'app.json'
    config=read_json(path)
    if config:
        if config.get('PAPER_RUNTIME')!=str(layout.runtime) or config.get('PAPER_HOSTS')!=(settings['domain'] if settings['mode']=='https' else 'localhost,127.0.0.1'):
            raise DeploymentError('Saved application configuration does not match this installation.')
    else:
        config={'PAPER_PRODUCTION':'1' if settings['mode']=='https' else '0','PAPER_DEMO_LOGIN':'0',
                'PAPER_SECRET_KEY':secrets.token_urlsafe(64),'PAPER_RUNTIME':str(layout.runtime),
                'PAPER_HOSTS':settings['domain'] if settings['mode']=='https' else 'localhost,127.0.0.1',
                'PAPER_SSH_KNOWN_HOSTS':str(layout.config/'known_hosts')}
        if settings['mode']=='https':
            config.update(PAPER_PUBLIC_URL='https://'+settings['domain'],PGDATABASE='papertrail',PGUSER='papertrail',
                          PGPASSWORD=secrets.token_urlsafe(48),PGHOST=str(layout.socket),PGPORT='5432',PGSSLMODE='disable')
    config['PAPER_LATEX_ROOT']=str(latex)
    (layout.config/'known_hosts').touch(mode=0o600,exist_ok=True)
    atomic_json(path,config)


def write_network(layout,settings):
    atomic_json(layout.config/'service.json',settings)
    if settings['mode']=='https':
        (layout.config/'Caddyfile').write_text(caddyfile(settings['domain'],settings['port']))
        (layout.config/'proxy-snippet.caddy').write_text(caddyfile(settings['domain'],settings['port'],standalone=False))
        (layout.config/'proxy-snippet.nginx').write_text(nginx_snippet(settings['domain'],settings['port']))


def stop(layout,settings,all_services=False):
    if settings['mode']=='https':
        if settings['proxy']=='managed':service(layout,'stop','proxy')
        service(layout,'stop','application')
        if all_services:service(layout,'stop','database')
    else:
        pidfile=layout.control/'local-process.json'
        value=read_json(pidfile)
        if active(layout,settings):
            if not value or value.get('host')!=socket.getfqdn():raise DeploymentError('Local service owner cannot be verified; no process was stopped.')
            # Target the recorded wrapper, not tmux's current pane: a user's tmux
            # window numbering or active pane can change after startup.
            process=Path('/proc')/str(value['pid'])
            try:
                command=(process/'cmdline').read_bytes().split(b'\0')
                expected=str(Path(settings['release'])/'deploy/portable_service.py').encode()
                if process.stat().st_uid!=os.geteuid() or expected not in command or str(layout.root).encode() not in command:
                    raise DeploymentError('Local process identity changed; no process was stopped.')
                os.kill(value['pid'],signal.SIGTERM)
            except FileNotFoundError:
                raise DeploymentError('Recorded local process has exited but its tmux session remains; inspect that session before retrying.') from None
            for _ in range(50):
                if not active(layout,settings):break
                time.sleep(.2)
            else:raise DeploymentError('Local service is still stopping. Retry shortly; it was not forcibly killed.')


def start(layout,settings):
    layout.check(settings['mode'])
    if active(layout,settings):
        ready(settings['domain'],settings['version'],port=settings['port'])
        if settings['mode']=='https' and settings['proxy']=='managed':service(layout,'start','proxy')
        return
    check_port(settings['port'])
    if settings['mode']=='https':
        service(layout,'start','database');service(layout,'start','application')
    else:
        args=[settings['python'],str(Path(settings['release'])/'deploy/portable_service.py'),str(layout.root),'application']
        execute(layout,['tmux','new-session','-d','-s',layout.name,shlex.join(args)],retain_lock=False)
    try:
        for _ in range(45):
            try:
                ready(settings['domain'],settings['version'],port=settings['port']);break
            except Exception:time.sleep(1)
        else:raise DeploymentError('Readiness failed. See '+str(layout.logs/'application/service.log'))
        if settings['mode']=='https' and settings['proxy']=='managed':service(layout,'start','proxy')
    except BaseException:
        stop(layout,settings);raise


def installation_record(layout,settings,manifest,identity):
    return dict(settings,format=1,layout=2,install_dir=str(layout.root),storage_format=manifest['storage_format'],
                release_id=manifest['release_id'],source_digest=identity,
                migrations={n:s for n,s in manifest['files'].items() if n.startswith('workspace/migrations/')},
                config=str(layout.config/'app.json'))


def install(layout,args,identity,build):
    """Caller holds layout lock. build() writes only to owned destination work paths."""
    installed=read_json(layout.installation);pending=read_json(layout.operation)
    if pending and (pending.get('kind')!='install' or pending.get('source_digest')!=identity):
        raise DeploymentError('An interrupted operation exists. Resume its exact source revision/command; do not delete its journal.')
    settings=settings_for(layout,args,pending or installed or {})
    prerequisites(settings['mode'],settings['proxy'])
    if installed and installed['source_digest']==identity and not pending:
        verify_release(Path(installed['release']),read_json(Path(installed['release'])/'manifest.json'))
        database_stopped=installed['mode']=='https' and not active(layout,installed,'database')
        if database_stopped:service(layout,'start','database')
        try:manage(layout,installed,'check_installation','--latex')
        finally:
            if database_stopped:service(layout,'stop','database')
        print('This exact release is already installed. Accounts and data are unchanged.')
        return installed
    if not installed and not pending:
        check_port(settings['port'])
        if settings['mode']=='https' and settings['proxy']=='managed':public_ports()
    if not pending:
        pending=dict(settings,kind='install',source_digest=identity,phase='preparing',backup=None)
        atomic_json(layout.operation,pending)
    bundle=build();manifest=inspect_bundle(bundle)
    try:compatible(manifest,installed)
    except DeploymentError:
        if pending['phase']=='preparing' and not pending['backup']:layout.operation.unlink()
        raise
    release=prepare_release(layout,bundle,manifest)
    latex=prepare_latex(layout,release)
    settings.update(release=str(release),version=manifest['version'],python=str(private_runtime.python(layout)),latex=str(latex))
    if settings['mode']=='https':
        settings['postgres']=str(private_runtime.postgres(layout))
        if settings['proxy']=='managed':settings['caddy']=str(private_runtime.caddy(layout))
    atomic_json(layout.root/'.activation-block.json',{'reason':'Installation or upgrade in progress'})
    if installed:
        stop(layout,installed)
        if not pending['backup']:
            pending['backup']=str(snapshot(layout,installed))
            atomic_json(layout.operation,pending)
    # Once activation starts a retry must stop the incomplete version first.
    if pending['phase']=='activating':stop(layout,settings)
    write_config(layout,settings,latex);write_network(layout,settings)
    for component in ('application','database','proxy'):
        (layout.logs/component).mkdir(exist_ok=True,mode=0o700)
        (layout.temp/component).mkdir(exist_ok=True,mode=0o700)
    if settings['mode']=='https':
        init_database(layout,settings)
        layout.prepare_service_paths(latex)
        register(layout,settings)
        service(layout,'start','database');provision_database(layout,settings)
    pending['phase']='migrating';atomic_json(layout.operation,pending)
    try:
        manage(layout,settings,'migrate','--noinput')
        if manage(layout,settings,'bootstrap_root','--status',capture=True)=='absent':
            if args.root_password_stdin:
                password=sys.stdin.readline(10002).rstrip('\n')
            else:password=password_prompt('Choose the website root password (hidden): ')
            manage(layout,settings,'bootstrap_root','--password-stdin',input=password+'\n')
        if settings['mode']=='https':manage(layout,settings,'check','--deploy','--fail-level','WARNING')
        manage(layout,settings,'check_installation','--latex')
        pending['phase']='activating';atomic_json(layout.operation,pending)
        (layout.root/'.activation-block.json').unlink(missing_ok=True)
        if settings['mode']=='https':
            start(layout,settings)
            for role in ('database','application',*(['proxy'] if settings['proxy']=='managed' else [])):
                service(layout,'enable',role)
        record=installation_record(layout,settings,manifest,identity)
        atomic_json(layout.installation,record)
        layout.operation.unlink()
    except BaseException:
        atomic_json(layout.root/'.activation-block.json',{'reason':'Installation needs to be resumed'})
        if active(layout,settings):stop(layout,settings)
        raise
    print('Installed Papertrail '+manifest['version']+' in '+str(layout.root)+'. Sign in as root with your chosen password.')
    if settings['mode']=='https' and settings['proxy']=='external':
        print('Apply the existing-proxy route from '+str(layout.config/'proxy-snippet.caddy')+' or proxy-snippet.nginx.')
    if pending['backup']:print('Pre-upgrade backup: '+pending['backup'])
    return record


def snapshot(layout,settings):
    """Cold backup: both database and application are stopped; symlinks are copied."""
    stop(layout,settings,all_services=True)
    name=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(4)
    staging=layout.backups/('.incomplete-'+name);staging.mkdir(mode=0o700)
    for name in ('data','config',*(['database'] if settings['mode']=='https' else [])):
        shutil.copytree(layout.root/name,staging/name,symlinks=True)
    atomic_json(staging/'installation.json',settings)
    atomic_json(staging/'backup.json',{'format':1,'installation_id':layout.check()['id'],
                                     'files':tree_hashes(staging)})
    sync_tree(staging)
    target=layout.backups/staging.name.removeprefix('.incomplete-')
    staging.rename(target)
    with directory_fd(layout.backups) as fd:os.fsync(fd)
    return target


def tree_hashes(root):
    values={}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():values[path.relative_to(root).as_posix()]={'link':os.readlink(path)}
        elif path.is_file():values[path.relative_to(root).as_posix()]={'sha256':private_runtime.checksum(path)}
    return values


def sync_tree(root):
    for path in root.rglob('*'):
        if path.is_file() and not path.is_symlink():
            with path.open('rb') as stream:os.fsync(stream.fileno())
    for path in sorted([root,*[p for p in root.rglob('*') if p.is_dir() and not p.is_symlink()]],reverse=True):
        with directory_fd(path) as fd:os.fsync(fd)


def restore(layout,backup):
    backup=Path(backup).expanduser().resolve()
    if backup.parent!=layout.backups or backup.name.startswith('.'):
        raise DeploymentError('Choose a completed backup inside '+str(layout.backups))
    record=read_json(backup/'backup.json') or {}
    if record.get('format')!=1 or record.get('installation_id')!=layout.check()['id']:
        raise DeploymentError('Backup does not belong to this installation.')
    actual=tree_hashes(backup);actual.pop('backup.json',None)
    if actual!=record['files']:raise DeploymentError('Backup checksum failed. Current data was not changed.')
    saved=read_json(backup/'installation.json')
    verify_release(Path(saved['release']),read_json(Path(saved['release'])/'manifest.json'))
    pending=read_json(layout.operation)
    if pending and (pending.get('kind')!='restore' or pending.get('backup')!=str(backup)):
        # A completed backup can replace an interrupted upgrade, but not a different restore.
        if pending.get('kind')!='install':raise DeploymentError('Resume the original interrupted operation first.')
        atomic_json(layout.control/'interrupted-install.json',pending);pending=None
    current=read_json(layout.installation) or saved
    atomic_json(layout.root/'.activation-block.json',{'reason':'Restore in progress'})
    stop(layout,current,all_services=True)
    if not pending:
        pending={'kind':'restore','backup':str(backup),'phase':'copying','id':secrets.token_hex(12)}
        atomic_json(layout.operation,pending)
    stage=layout.temp/('restore-'+pending['id'])
    previous=layout.temp/('before-restore-'+pending['id'])
    parts=['data','config',*(['database'] if saved['mode']=='https' else [])]
    if pending['phase']=='copying':
        artifact_directory(layout,stage);stage.mkdir(mode=0o700)
        for name in parts:shutil.copytree(backup/name,stage/name,symlinks=True)
        sync_tree(stage)
        layout.artifact(previous)
        previous.mkdir(mode=0o700,exist_ok=True)
        pending['phase']='swapping';atomic_json(layout.operation,pending)
    if pending['phase']=='swapping':
        for name in parts:
            source=stage/name;destination=layout.root/name;old=previous/name
            if source.exists():
                if destination.exists():
                    if old.exists():raise DeploymentError('Unexpected restore paths; saved data was preserved for inspection.')
                    destination.rename(old)
                source.rename(destination)
                with directory_fd(layout.root) as fd:os.fsync(fd)
        pending['phase']='checking';atomic_json(layout.operation,pending)
    if saved['mode']=='https':register(layout,saved);service(layout,'start','database')
    manage(layout,saved,'check_installation','--latex')
    atomic_json(layout.installation,saved)
    # Keep the replaced data for explicit operator inspection, never auto-delete it.
    layout.artifact(previous,complete=True)
    layout.remove_partial(stage)
    (layout.root/'.activation-block.json').unlink(missing_ok=True)
    layout.operation.unlink()
    print('Restored matching code and data. Replaced files retained in '+str(previous)+'. Run ./run.sh to start.')


def change_port(layout,settings,target):
    target=port_number(target);path=layout.control/'port-change.json';pending=read_json(path)
    if pending and pending['target']!=target:raise DeploymentError('Resume the interrupted port change to '+str(pending['target']))
    if not pending and target==settings['port']:print('Application port is already '+str(target));return
    if not pending:
        check_port(target)
        pending={'target':target,'previous':settings,'running':active(layout,settings)}
        atomic_json(path,pending)
    previous=pending['previous']
    stop(layout,previous)
    updated=dict(previous,port=target)
    try:
        check_port(target)
        write_network(layout,updated)
        if pending['running']:start(layout,updated)
        atomic_json(layout.installation,updated)
        path.unlink()
    except BaseException:
        stop(layout,updated);write_network(layout,previous)
        atomic_json(layout.installation,previous)
        if pending['running']:start(layout,previous)
        # Retain the intent so an interruption/failed rollback is retryable.
        raise
    print('Application port: '+str(target)+'. Public HTTPS still uses 443.')
    if updated['mode']=='https' and updated['proxy']=='external':
        print('Update your existing proxy using '+str(layout.config/'proxy-snippet.caddy')+' or proxy-snippet.nginx.')
