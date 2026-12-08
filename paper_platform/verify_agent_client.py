#!/usr/bin/env python3
"""Exercise an extracted client against synthetic HTTP/agent peers, without real accounts or models."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

PEER = '''import json, sys
from uuid import uuid4
if '--version' in sys.argv:
 print('codex-cli 0.174.0'); raise SystemExit(0)
if sys.argv[1:]==['login','status']: raise SystemExit(0)
assert 'app-server' in sys.argv, sys.argv
def emit(v): print(json.dumps(v),flush=True)
for line in sys.stdin:
 v=json.loads(line); method=v.get('method'); identity=v.get('id')
 if method=='initialize': emit({'id':identity,'result':{}})
 elif method in ('thread/start','thread/resume'):
  session=v['params'].get('threadId') or str(uuid4())
  emit({'id':identity,'result':{'thread':{'id':session}}})
 elif method=='turn/start':
  emit({'id':identity,'result':{'turn':{'id':'test-turn'}}})
  emit({'method':'item/completed','params':{'item':{'id':'answer','type':'agentMessage','text':'Synthetic response '+session}}})
  emit({'method':'turn/completed','params':{'turn':{'id':'test-turn','status':'completed'}}})
'''


def verify(bundle):
    paper, actor = str(uuid4()), 'agent:'+str(uuid4())
    state = {'chats':{}, 'queue':[], 'completed':[], 'calls':[], 'service':None, 'protocol':None}

    def job(row):
        return {'id':str(uuid4()),'kind':'initialize','chat_id':row['id'],'paper_id':paper,
                'claim':str(uuid4()),'token':'synthetic-job-token','session_id':row['session_id'],
                'context':{'branch':'master','base_commit':'commit-1'},'body':'Synthetic request',
                'messages':[],'review_first':True}

    class API(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self): self.respond(None)
        def do_POST(self): self.respond(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        def respond(self, body):
            path=self.path.removeprefix('/api/')
            state['calls'].append((self.command,path,body))
            try:
                if path=='capabilities/':
                    result={'actor':{'kind':'agent','id':actor},'permissions':{},'capabilities':{}}
                    if state['protocol'] is not None:result['agent_worker']={'protocols':[state['protocol']]}
                elif path=='schema/?mcp=1':result={'version':'0.28.0'}
                elif path=='chat/services/':
                    if body:state['service']=body
                    result=state['service'] if body else {'items':[state['service']]}
                elif path.endswith('/claim/'):
                    result={'job':state['queue'].pop(0) if state['queue'] else None}
                elif path.startswith('chat/services/'):result={}
                elif path==f'papers/{paper}/chat/' and body:
                    identity=self.headers['Idempotency-Key']
                    if identity not in state['chats']:
                        row={'id':identity,'paper_id':paper,'service_id':body['service_id'],
                             'branch':body['branch'],'session_id':body['session_id'],'title':body['title']}
                        state['chats'][identity]=row;state['queue'].append(job(row))
                    result=state['chats'][identity]
                elif path==f'papers/{paper}/chat/?archived=1':result={'items':list(state['chats'].values())}
                elif path.startswith(f'papers/{paper}/chat/'):
                    result=state['chats'][path.split('/')[3]]
                elif path.startswith(f'papers/{paper}/discussions/'):
                    result={'paper_id':paper,'branch':'master','commit_id':'commit-1','threads':[]}
                elif path.startswith(f'papers/{paper}/?'):
                    result={'id':'commit-1','state':{'title':'Synthetic paper','experiments':{}}}
                elif path.startswith('chat/jobs/'):
                    if body['action']=='session':
                        # One job at a time, with the most recently claimed row.
                        calls=[call[2] for call in state['calls'] if call[1]==f'papers/{paper}/chat/' and call[2]]
                        for row in state['chats'].values():
                            if not row['session_id']: row['session_id']=body['session_id']
                    elif body['action'] in ('complete','fail'):state['completed'].append(body)
                    result={}
                else:raise AssertionError(path)
                data=json.dumps(result).encode();self.send_response(200)
            except Exception as error:
                data=json.dumps({'detail':str(error)}).encode();self.send_response(500)
            self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)))
            self.end_headers();self.wfile.write(data)

    with tempfile.TemporaryDirectory(prefix='papertrail client verification ') as directory:
        root=Path(directory); extract=root/'copy one';extract.mkdir()
        with tarfile.open(bundle) as archive: archive.extractall(extract,filter='data')
        client=next(extract.iterdir())
        fake=root/'fake-codex';fake.write_text('#!'+sys.executable+'\n'+PEER);fake.chmod(0o700)
        work=root/'research';work.mkdir()
        api=ThreadingHTTPServer(('127.0.0.1',0),API)
        threading.Thread(target=api.serve_forever,daemon=True).start()
        env={key:value for key,value in os.environ.items() if not key.startswith(('PAPER_','PYTHON','PIP_'))}
        env.update(PAPER_CLIENT_CACHE=str(root/'cache'),PAPER_API_URL=f'http://127.0.0.1:{api.server_port}',
                   PAPER_API_TOKEN='synthetic-worker-token',PATH='/usr/bin:/bin')

        def run(extra=(), expected=None):
            command=[str(client/'client_agent.sh'),'--agent','codex','--executable',str(fake),
                     '--cwd',str(work),'--state-dir',str(root/'state'),'--poll-interval','1',*extra]
            with (root/'worker.log').open('a+') as output:
                process=subprocess.Popen(command,env=env,stdout=output,stderr=output,start_new_session=True)
                try:
                    deadline=time.monotonic()+150
                    if expected is None:
                        code=process.wait(timeout=150)
                    else:
                        while len(state['completed'])<expected and process.poll() is None and time.monotonic()<deadline:
                            time.sleep(.1)
                        if len(state['completed'])<expected:
                            output.seek(0);raise AssertionError('Worker did not complete: '+output.read())
                        assert state['completed'][-1]['action']=='complete',state['completed'][-1]
                        process.send_signal(signal.SIGTERM);code=process.wait(timeout=20)
                    if code:
                        output.seek(0);raise AssertionError(f'Worker exit {code}: '+output.read())
                finally:
                    if process.poll() is None:os.killpg(process.pid,signal.SIGTERM);process.wait(timeout=20)

        try:
            run(['--check'])
            assert all(call[0]=='GET' for call in state['calls'])
            run(['--paper-id',paper],1)
            first=next(iter(state['chats'].values()));original=first['session_id']
            assert original
            moved=root/'copy moved';client.rename(moved);client=moved
            state['protocol']=1
            state['queue'].append(job(first))
            run([],2)
            assert len(state['chats'])==1 and original in state['completed'][-1]['body']
            run(['--new-session'],3)
            assert len(state['chats'])==2
            second=list(state['chats'].values())[-1]
            assert second['session_id']!=original
            state['queue'].append(job(first))
            run(['--paper-id',paper,'--session-id',original],4)
            assert original in state['completed'][-1]['body'] and len(state['chats'])==2
            journal=json.loads((root/'state/state.json').read_text())
            assert len(journal['sessions'])==2 and journal['startup_chats'][paper]==first['id']
            assert 'synthetic-worker-token' not in (root/'state/state.json').read_text()
            print('PASS: offline copied archive, spaces/relocation, compatibility 0.28/protocol1, stable restart/native ID, explicit new session, explicit resume, graceful stop; no real model calls.')
        finally:
            api.shutdown();api.server_close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    verify(parser.parse_args().bundle)
