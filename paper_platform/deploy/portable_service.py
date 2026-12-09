"""Unprivileged service entry with mount verification and bounded destination logs."""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deploy.storage import Layout, read_json


def command(layout, settings, component):
    release=Path(settings['release'])
    environment=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',TMPDIR=str(layout.temp/component),
                     HOME=str(layout.runtime if component=='application' else layout.root/'proxy'),
                     XDG_CACHE_HOME=str(layout.temp/component),XDG_CONFIG_HOME=str(layout.temp/component))
    # Do not inherit operator database settings into a service.
    for key in list(environment):
        if key.startswith('PG'):environment.pop(key)
    if component=='application':
        environment['PAPER_CONFIG_FILE']=str(layout.config/'app.json')
        args=[str(release/'.venv/bin/python'),str(release/'serve.py'),str(settings['port'])]
    elif component=='database':
        environment['HOME']=str(layout.database)
        args=[settings['postgres']+'/postgres','-D',str(layout.database),'-k',str(layout.socket),'-h','','-p','5432']
    elif component=='proxy':
        environment.update(XDG_DATA_HOME=str(layout.root/'proxy'),XDG_CONFIG_HOME=str(layout.root/'proxy'))
        args=[settings['caddy'],'run','--config',str(layout.config/'Caddyfile'),'--adapter','caddyfile']
    else:raise ValueError('Unknown service component')
    return args,environment


def serve(root,component):
    layout=Layout(root);layout.check(service_namespace=True)
    if component=='application' and (layout.root/'.activation-block.json').exists():
        raise SystemExit('Papertrail activation is blocked. Resume the interrupted installation or restore before starting.')
    settings=read_json(layout.config/'service.json')
    layout.check(settings['mode'],service_namespace=True)
    if settings['mode']=='local':
        from deploy.storage import atomic_json
        import socket
        atomic_json(layout.control/'local-process.json',{'pid':os.getpid(),'host':socket.getfqdn()})
    handler=RotatingFileHandler(layout.logs/component/'service.log',maxBytes=5*1024*1024,backupCount=3)
    logger=logging.getLogger('papertrail-service');logger.setLevel(logging.INFO);logger.addHandler(handler)
    args,env=command(layout,settings,component)
    child=subprocess.Popen(args,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
    def stop(*_):
        try:os.killpg(child.pid,signal.SIGINT if component=='database' else signal.SIGTERM)
        except ProcessLookupError:pass
    for kind in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(kind,stop)
    try:
        for block in iter(lambda:child.stdout.read1(4096),b''):
            logger.info(block.decode(errors='replace').rstrip())
        return child.wait()
    finally:
        stop()
        try:child.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid,signal.SIGKILL);child.wait()
        handler.close()


if __name__=='__main__':sys.exit(serve(sys.argv[1],sys.argv[2]))
