"""Real tmux/HTTP port switching in a temporary checkout, never the live site."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

import setup_cli as cli
from deploy.release import DeploymentError


@unittest.skipUnless(shutil.which('tmux') and shutil.which('curl'), 'tmux and curl required')
class LauncherIntegration(unittest.TestCase):
    def test_running_stopped_and_busy_port_preserve_saved_data(self):
        source=Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(prefix='papertrail port smoke ') as folder:
            root=Path(folder);app=root/'paper_platform';app.mkdir()
            for name in ('local-run.sh','runtime_lock.py'):
                shutil.copy2(source/name,app/name)
            (app/'.venv/bin').mkdir(parents=True)
            (app/'.venv/bin/python').symlink_to(sys.executable)
            (app/'frontend/dist').mkdir(parents=True)
            (app/'frontend/dist/index.html').write_text('test fixture')
            # This fixture exercises the production launcher and lock with a real
            # local HTTP listener, not database/LaTeX bootstrapping.
            (app/'serve.py').write_text('''import os,sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
from runtime_lock import RuntimeLock
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200);self.end_headers();self.wfile.write(b'port fixture')
    def log_message(self,*args): pass
with RuntimeLock(Path(os.environ['PAPER_RUNTIME'])/'service.lock',port=int(sys.argv[1])):
    HTTPServer(('127.0.0.1',int(sys.argv[1])),Handler).serve_forever()
''')
            def free_port():
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1',0));return sock.getsockname()[1]
            old,new=free_port(),free_port()
            while new==old: new=free_port()
            state={'format':1,'mode':'local','port':old,'version':'0.30.0','config':str(app/'.runtime/launcher/local.json')}
            with patch.object(cli,'APP',app), patch.object(cli,'STATE',app/'.runtime/launcher/installation.json'), \
                 patch.object(cli,'LOCAL_CONFIG',Path(state['config'])):
                cli.atomic_json(cli.STATE,state)
                env=cli.launcher_environment(state)
                fixture=app/'.runtime/preview/preserved.json';fixture.parent.mkdir(parents=True)
                fixture.write_text('{"paper":"retained","account":"fixture"}')
                try:
                    cli.execute(['bash',app/'local-run.sh','--start'],env=env)
                    with socket.socket() as occupied:
                        occupied.bind(('127.0.0.1',0));occupied.listen()
                        with self.assertRaises(DeploymentError): cli.set_local_port(state,occupied.getsockname()[1])
                        with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{old}/',timeout=3) as response:
                            self.assertEqual(response.read(),b'port fixture')
                    cli.set_local_port(state,new)
                    self.assertEqual(cli.read_state()['port'],new)
                    with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{new}/',timeout=3) as response:
                        self.assertEqual(response.read(),b'port fixture')
                    with socket.socket() as sock:
                        self.assertNotEqual(sock.connect_ex(('127.0.0.1',old)),0)
                    cli.execute(['bash',app/'local-run.sh','--stop'],env=cli.launcher_environment(cli.read_state()))
                    cli.set_local_port(cli.read_state(),old)
                    self.assertFalse(cli.local_running(cli.launcher_environment(cli.read_state())))
                    self.assertEqual(json.loads(fixture.read_text())['paper'],'retained')
                finally:
                    subprocess.run(['bash',app/'local-run.sh','--stop'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


if __name__=='__main__': unittest.main()
