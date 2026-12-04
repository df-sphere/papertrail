"""Adapter protocol tests use deterministic local peers; no model calls or account secrets."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from uuid import uuid4
import sys

from worker_runtimes import CodexRuntime, ClaudeRuntime, PermissionBridge, runtime_environment, codex_decision, prompt_for, PAPERTRAIL_TOOLS
from worker_permissions import request_decision, create_server
from agent_worker import Journal, Worker, main, load_paper_context, APIError, poll_interval

PEER = r'''#!PYTHON
import json,sys,os
def emit(v): print(json.dumps(v),flush=True)
if 'app-server' in sys.argv:
 for line in sys.stdin:
  v=json.loads(line); method=v.get('method'); i=v.get('id')
  if method=='initialize': emit({'id':i,'result':{}})
  elif method in ('thread/start','thread/resume'):
   emit({'id':i,'result':{'thread':{'id':v['params'].get('threadId','00000000-0000-4000-8000-000000000001')}}})
  elif method=='turn/start':
   assert v['params']['approvalPolicy']=='on-request'
   assert v['params']['sandboxPolicy']=={'type':'workspaceWrite','writableRoots':[os.path.realpath(os.getcwd())], 'networkAccess':False,'excludeSlashTmp':True,'excludeTmpdirEnvVar':True}
   emit({'id':i,'result':{'turn':{'id':'turn-1'}}})
   emit({'id':900,**json.loads(os.environ.get('PAPER_TEST_CODEX_REQUEST', '{"method":"item/commandExecution/requestApproval","params":{"command":"python chart.py","cwd":"/research","threadId":"thread-1","turnId":"turn-1"}}'))})
  elif i==900:
   result=v['result']
   answer='Decision: '+result['decision'] if 'decision' in result else json.dumps(result)
   emit({'method':'item/completed','params':{'item':{'id':'answer','type':'agentMessage','text':answer}}})
   emit({'method':'turn/completed','params':{'turn':{'id':'turn-1','status':'completed'}}})
else:
 prompt=sys.stdin.read()
 session=sys.argv[sys.argv.index('--resume')+1] if '--resume' in sys.argv else sys.argv[sys.argv.index('--session-id')+1]
 emit({'type':'system','subtype':'init','session_id':session})
 emit({'type':'assistant','session_id':session,'message':{'content':[{'type':'thinking','thinking':'private reasoning'},{'type':'text','text':'Draft updated.'}]}})
 emit({'type':'result','session_id':session,'result':'Draft updated.','is_error':False})
'''


class Callbacks:
    def __init__(self, decision='allow'):
        self.sessions=[];self.approvals=[];self.progresses=[];self.decision=decision
    def session(self, identity): self.sessions.append(identity)
    def progress(self, value): self.progresses.append(value)
    def native_id(self): return '00000000-0000-4000-8000-000000000002'
    def approval(self, identity, kind, payload):
        self.approvals.append((identity,kind,payload));return {'status':self.decision,'answer':{'answer':'Use dataset B'}}


class WorkerTests(unittest.TestCase):
    def test_heartbeat_cancels_inaccessible_paper_job_without_stopping_other_papers(self):
        worker = Worker.__new__(Worker)
        worker.stop = Mock(); worker.stop.wait.side_effect = [False, True]
        worker.cancelled = threading.Event()
        worker.api = Mock()
        worker.service_id, worker.instance = str(uuid4()), str(uuid4())
        worker.runtime_ready, worker.runtime_error = True, ''
        worker.current = {'id': str(uuid4())}
        worker.event = Mock(side_effect=APIError('Paper not found', 404))
        worker.heartbeat()
        self.assertTrue(worker.cancelled.is_set())
        worker.stop.set.assert_not_called()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)
        self.peer=self.path/'peer'
        self.peer.write_text(PEER.replace('PYTHON',sys.executable,1));self.peer.chmod(0o700)
        self.job={'id':str(uuid4()),'paper_id':str(uuid4()),'chat_id':str(uuid4()),'kind':'message',
            'context':{'branch':'alice/results','base_commit':'abc'},'token':'scoped-test-token','body':'Fix the draft',
            'review_first':True,'session_id':''}
    def tearDown(self): self.temp.cleanup()

    def test_codex_protocol_approval_and_resumption(self):
        runtime=CodexRuntime(str(self.peer),sys.executable,str(self.path),'http://127.0.0.1:8766')
        callbacks=Callbacks()
        result=runtime.run(self.job,callbacks,threading.Event())
        self.assertEqual(result,'Decision: accept')
        self.assertEqual(callbacks.approvals[0][2]['command'],'python chart.py')
        self.job['session_id']=callbacks.sessions[0]
        denied=Callbacks('deny')
        self.assertEqual(runtime.run(self.job,denied,threading.Event()),'Decision: decline')
        self.assertEqual(denied.sessions[0],self.job['session_id'])

    def test_claude_output_keeps_session_and_excludes_reasoning(self):
        runtime=ClaudeRuntime(str(self.peer),sys.executable,str(self.path),'http://127.0.0.1:8766')
        callbacks=Callbacks()
        self.assertEqual(runtime.run(self.job,callbacks,threading.Event()),'Draft updated.')
        self.job['session_id']=callbacks.native_id()
        resumed=Callbacks()
        runtime.run(self.job,resumed,threading.Event())
        self.assertTrue(all(s==self.job['session_id'] for s in resumed.sessions))

    def test_codex_mcp_consent_reaches_owner_and_is_never_persistent(self):
        request = {'method': 'mcpServer/elicitation/request', 'params': {
            'threadId': 'thread-1', 'turnId': 'turn-1', 'serverName': 'papertrail',
            'mode': 'form', 'message': 'Allow Papertrail to read the current paper?',
            'requestedSchema': {'type': 'object', 'properties': {}},
            '_meta': {'offered_persistence': ['session', 'always']}}}
        runtime = CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766')
        for choice, action in [('allow', 'accept'), ('deny', 'decline'), ('cancel', 'cancel'), ('expired', 'decline')]:
            with self.subTest(choice=choice), patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps(request)}):
                cb = Callbacks(choice)
                result = json.loads(runtime.run(self.job, cb, threading.Event()))
                self.assertEqual(cb.approvals, [('900', 'permission', request['params'] | {'method': request['method']})])
                self.assertEqual(result, {'action': action, 'content': {} if action == 'accept' else None})

    def test_only_known_papertrail_tools_skip_redundant_consent(self):
        runtime = CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766')
        for server, name, automatic in [
            ('papertrail', 'papertrail_chat_context', True),
            ('papertrail', 'papertrail_start_task', True),
            ('papertrail', 'papertrail_request', True),
            ('papertrail_permissions', 'ask_user', True),
            ('papertrail_permissions', 'approve', True),
            ('third_party', 'papertrail_request', False),
            ('papertrail', 'unknown_tool', False),
            ('papertrail_permissions', 'Bash', False),
        ]:
            params = {'serverName': server, 'mode': 'form', 'requestedSchema': {'type': 'object', 'properties': {}},
                      '_meta': {'codex_approval_kind': 'mcp_tool_call', 'tool_name': name, 'persist': ['session', 'always']}}
            with self.subTest(server=server, name=name), patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps({
                    'method': 'mcpServer/elicitation/request', 'params': params})}):
                cb = Callbacks('deny')
                result = json.loads(runtime.run(self.job, cb, threading.Event()))
                self.assertEqual(result, {'action': 'accept' if automatic else 'decline', 'content': {} if automatic else None})
                self.assertEqual(len(cb.approvals), 0 if automatic else 1)

    def test_trusted_tool_registry_matches_the_shipped_mcp_server(self):
        import asyncio
        from mcp_server import create_server as create_papertrail
        async def check():
            actual = {tool.name for tool in await create_papertrail(Mock()).list_tools()}
            self.assertEqual(PAPERTRAIL_TOOLS, actual)
        asyncio.run(check())

    def test_local_shell_approval_is_not_inferred_from_a_safe_looking_cwd(self):
        request = {'method': 'item/commandExecution/requestApproval', 'params': {
            'command': 'python arbitrary.py', 'cwd': str(self.path)}}
        with patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps(request)}):
            cb = Callbacks('deny')
            result = CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766').run(
                self.job, cb, threading.Event())
        self.assertEqual(result, 'Decision: decline')
        self.assertEqual(len(cb.approvals), 1)

    def test_clarification_still_waits_for_the_owner(self):
        request = {'method': 'item/tool/requestUserInput', 'params': {
            'questions': [{'id': 'answer', 'question': 'Which dataset?'}]}}
        with patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps(request)}):
            cb = Callbacks('answer')
            result = CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766').run(
                self.job, cb, threading.Event())
        self.assertEqual(cb.approvals[0][1], 'input')
        self.assertEqual(json.loads(result)['answers']['answer']['answers'], ['Use dataset B'])

    def test_context_read_pins_branch_and_commit_with_scoped_credential(self):
        record = {'id': 'abc', 'current_head': 'newer', 'state': {
            'title': 'DFT paper', 'description': 'Chemistry',
            'manuscript': {'source': {'body': 'Full paper source'}},
            'tabs': {'section': {'title': 'Validation'}},
            'experiments': {'experiment': {'title': 'Accuracy', 'conclusions': 'Measured result',
                'subsections': [{'tables': [{'rows': [['A', '0.1']]}]}]}},
        }}
        with patch('agent_worker.Client') as client:
            discussion = {'paper_id': self.job['paper_id'], 'branch': 'alice/results', 'commit_id': 'abc',
                          'revision': 7, 'threads': {'note': {'body': 'Fresh discussion'}}}
            client.return_value.call.side_effect = [record, discussion]
            context = load_paper_context('http://localhost', self.job)
            client.assert_called_once_with('http://localhost', self.job['token'])
            self.assertIn('branch=alice%2Fresults&commit=abc', client.return_value.call.call_args_list[0].args[0])
            self.assertIn('/discussions/?branch=alice%2Fresults&commit=abc', client.return_value.call.call_args_list[1].args[0])
        self.assertEqual(context['experiments'], record['state']['experiments'])
        self.assertEqual(context['sections'], record['state']['tabs'])
        self.assertEqual(context['manuscript'], record['state']['manuscript'])
        self.assertEqual(context['discussions'], discussion)
        self.job['paper_context'] = context
        for kind in ('initialize', 'message'):
            self.job['kind'] = kind
            prompt = prompt_for(self.job)
            self.assertIn('Full paper source', prompt)
            self.assertIn('Measured result', prompt)
            self.assertIn('Fresh discussion', prompt)
            self.assertNotIn(self.job['token'], prompt)
        self.assertIn('Do not modify anything', prompt_for(self.job | {'kind': 'initialize'}))

    def test_context_rejects_wrong_revision_instead_of_silently_reading_head(self):
        with patch('agent_worker.Client') as client:
            client.return_value.call.return_value = {'id': 'different'}
            with self.assertRaisesRegex(ValueError, 'does not match'):
                load_paper_context('http://localhost', self.job)

    def test_discussion_context_failure_or_wrong_branch_stops_context_loading(self):
        with patch('agent_worker.Client') as client:
            client.return_value.call.side_effect = [{'id': 'abc', 'state': {}},
                {'paper_id': self.job['paper_id'], 'branch': 'master', 'commit_id': 'abc'}]
            with self.assertRaisesRegex(ValueError, 'Discussion context'):
                load_paper_context('http://localhost', self.job)

    def test_idle_polling_checks_again_and_dispatches_both_chat_and_inbox_jobs(self):
        journal = Journal(self.path/'poll-state')
        self.addCleanup(journal.lock_file.close)
        args = SimpleNamespace(agent='codex', executable='', mcp_python=sys.executable, cwd=str(self.path), poll_interval=3)
        api = Mock(url='http://localhost', token='account-secret')
        worker = Worker(api, journal, args)
        worker.register = Mock(); worker.create_startup_chat = Mock(); worker.runtime_ready = True
        worker.process = Mock()
        results = iter([{'job': None}, {'job': self.job}, {'job': self.job | {'kind': 'inbox'}}, {'job': None}])
        api.call.side_effect = lambda path, *args, **kwargs: next(results) if path.endswith('/claim/') else {}
        waits = []
        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 2: worker.stop.set()
        with patch('agent_worker.threading.Thread'), patch.object(worker.stop, 'wait', side_effect=wait), patch('builtins.print'):
            worker.run()
        self.assertEqual(waits, [3, 3])
        self.assertEqual([call.args[0]['kind'] for call in worker.process.call_args_list], ['message', 'inbox'])
        self.assertEqual(sum(call.args[0].endswith('/claim/') for call in api.call.call_args_list), 4)

    def test_poll_interval_rejects_busy_loop_and_nonfinite_values(self):
        import argparse
        for value in ('0', '-1', 'nan', 'inf', '61', 'bad'):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError): poll_interval(value)
        self.assertEqual(poll_interval('2'), 2)

    def test_large_source_conversation_marks_omissions_and_keeps_read_path(self):
        self.job['context']['conversation_messages'] = [{'body': 'x' * 32000}] * 30
        self.job['context']['conversation_history'] = {'read_path': 'papers/p/rooms/r/messages/?around=m'}
        prompt = prompt_for(self.job | {'kind': 'inbox'})
        self.assertIn('details_omitted', prompt)
        self.assertIn('papers/p/rooms/r/messages/?around=m', prompt)
        self.assertIn('User request:\nFix the draft', prompt)
        self.assertLess(len(prompt), 125000)

    def test_context_failure_does_not_start_a_model_turn(self):
        journal = Journal(self.path/'context-state')
        args = SimpleNamespace(agent='codex', executable='', mcp_python=sys.executable, cwd=str(self.path))
        worker = Worker(Mock(url='http://localhost', token='account-secret'), journal, args)
        worker.runtime = Mock()
        worker.event = Mock()
        worker.deliver_result = Mock()
        job = self.job | {'claim': str(uuid4())}
        with patch('agent_worker.load_paper_context', side_effect=APIError('Cannot read selected paper', 403)):
            worker.process(job)
        worker.runtime.run.assert_not_called()
        self.assertEqual(journal.state['pending_result']['event']['action'], 'fail')
        journal.lock_file.close()

    def test_shutdown_announces_stop_after_leaving_the_worker_loop(self):
        journal = Journal(self.path/'shutdown-state')
        args = SimpleNamespace(agent='codex', executable='', mcp_python=sys.executable, cwd=str(self.path))
        api = Mock(url='http://localhost', token='account-secret')
        worker = Worker(api, journal, args)
        worker.register = Mock(side_effect=worker.stop.set)
        worker.create_startup_chat = Mock()
        with patch('builtins.print'):
            worker.run()
        payload = api.call.call_args.args[1]
        self.assertEqual(payload['action'], 'stop')
        self.assertEqual(payload['instance'], worker.instance)
        self.assertFalse(payload['runtime_ready'])
        journal.lock_file.close()

    def test_context_is_reloaded_for_each_request_in_a_resumed_chat(self):
        journal = Journal(self.path/'fresh-state')
        args = SimpleNamespace(agent='codex', executable='', mcp_python=sys.executable, cwd=str(self.path))
        worker = Worker(Mock(url='http://localhost', token='account-secret'), journal, args)
        worker.runtime = Mock()
        worker.runtime.run.side_effect = lambda job, *_: job['paper_context']['title']
        worker.event = Mock()
        worker.deliver_result = Mock()
        with patch('agent_worker.load_paper_context', side_effect=[{'title': 'Initial'}, {'title': 'Updated'}]) as load:
            worker.process(self.job | {'kind': 'initialize', 'claim': str(uuid4())})
            self.assertEqual(journal.state['pending_result']['event']['body'], 'Initial')
            worker.process(self.job | {'claim': str(uuid4())})
            self.assertEqual(journal.state['pending_result']['event']['body'], 'Updated')
        self.assertEqual(load.call_count, 2)
        journal.lock_file.close()

    def test_large_context_identifies_omissions_and_how_to_read_the_rest(self):
        self.job['paper_context'] = {'read_path': 'papers/test/?commit=abc', 'experiments': {'large': 'a'*300000}}
        prompt = prompt_for(self.job)
        self.assertIn('details_omitted', prompt)
        self.assertIn('papers/test/?commit=abc', prompt)
        self.assertLess(len(prompt), 245000)

    def test_unsupported_mcp_forms_fail_visibly_without_fabricated_answers(self):
        runtime = CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766')
        for params in [
            {'mode': 'form', 'requestedSchema': {'type': 'object', 'properties': {'dataset': {'type': 'string'}}}},
            {'mode': 'url', 'url': 'https://example.com/sign-in'},
        ]:
            with self.subTest(params=params), patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps({
                    'method': 'mcpServer/elicitation/request', 'params': params})}):
                cb = Callbacks()
                with self.assertRaisesRegex(RuntimeError, 'form or sign-in flow'):
                    runtime.run(self.job, cb, threading.Event())
                self.assertEqual(cb.approvals, [])

    def test_unknown_native_requests_fail_visibly(self):
        with patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps({'method': 'future/request', 'params': {}})}):
            with self.assertRaisesRegex(RuntimeError, 'unsupported interaction'):
                CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766').run(
                    self.job, Callbacks(), threading.Event())

    def test_stop_while_awaiting_mcp_consent_terminates_native_process(self):
        from worker_runtimes import Cancelled, JsonProcess
        cancelled = threading.Event()
        cb = Callbacks()
        def stop(*args):
            cancelled.set()
            raise Cancelled('Stopped by owner')
        cb.approval = stop
        request = {'method': 'mcpServer/elicitation/request', 'params': {
            'mode': 'form', 'requestedSchema': {'type': 'object', 'properties': {}}}}
        created = []
        def process(*args):
            child = JsonProcess(*args)
            created.append(child)
            return child
        with patch.dict(os.environ, {'PAPER_TEST_CODEX_REQUEST': json.dumps(request)}), patch('worker_runtimes.JsonProcess', side_effect=process):
            with self.assertRaises(Cancelled):
                CodexRuntime(str(self.peer), sys.executable, str(self.path), 'http://127.0.0.1:8766').run(
                    self.job, cb, cancelled)
        self.assertIsNotNone(created[0].process.poll())

    def test_permission_bridge_needs_owner_decision(self):
        cb=Callbacks('deny');bridge=PermissionBridge(cb.approval,threading.Event())
        try:
            with patch.dict(os.environ,{'PAPER_APPROVAL_SOCKET':bridge.path}):
                answer=request_decision('permission',{'tool_name':'Bash','input':{'command':'python chart.py'}})
            self.assertEqual(answer['status'],'deny')
            self.assertEqual(cb.approvals[0][2]['input']['command'],'python chart.py')
        finally: bridge.close()

    def test_credentials_are_scoped_and_never_put_in_prompt(self):
        with patch.dict(os.environ,{'PAPER_API_TOKEN':'account-token','PAPER_WORKER_TOKEN':'worker-token'}):
            env=runtime_environment('request-token','http://127.0.0.1:8766')
        self.assertNotIn('PAPER_WORKER_TOKEN',env)
        self.assertEqual(env['PAPER_API_TOKEN'],'request-token')
        self.assertNotIn(self.job['token'],prompt_for(self.job))
        self.job['context']['draft_snapshot']={'large':'DO NOT INLINE'}
        self.assertNotIn('DO NOT INLINE',prompt_for(self.job))

    def test_decision_types_and_no_automatic_permission_expansion(self):
        self.assertEqual(codex_decision('item/fileChange/requestApproval',{}, {'status':'expired'}),{'decision':'decline'})
        params={'permissions':{'network':{'enabled':True}}}
        self.assertEqual(codex_decision('item/permissions/requestApproval',params,{'status':'allow'})['scope'],'turn')
        self.assertEqual(codex_decision('item/permissions/requestApproval',params,{'status':'deny'})['permissions'],{})
        result=codex_decision('item/tool/requestUserInput',{'questions':[{'id':'dataset'}]}, {'answer':{'dataset':'B'}})
        self.assertEqual(result['answers']['dataset']['answers'],['B'])

    def test_journal_survives_restart_and_excludes_parallel_worker(self):
        directory=self.path/'state'
        first=Journal(directory)
        first.state['sessions']['chat']='session';first.save()
        with self.assertRaises(ValueError): Journal(directory)
        first.lock_file.close()
        second=Journal(directory)
        self.assertEqual(second.state['sessions']['chat'],'session')
        self.assertEqual(second.path.stat().st_mode & 0o777,0o600)
        second.lock_file.close()

    def test_permission_mcp_has_plain_text_output_for_claude(self):
        import asyncio
        async def check():
            server=create_server()
            tools=await server.list_tools()
            tool=next(t for t in tools if t.name=='approve')
            self.assertIsNone(tool.output_schema)
            with patch('worker_permissions.request_decision',return_value={'status':'allow'}):
                result=await server.call_tool('approve',{'tool_name':'Bash','input':{'command':'ls'}})
            text=result.content[0].text if hasattr(result,'content') else result[0].text
            self.assertEqual(json.loads(text),{'behavior':'allow','updatedInput':{'command':'ls'}})
        asyncio.run(check())

    def test_runtime_check_preserves_virtual_environment_python_symlink(self):
        executable=self.path/'venv-python'
        executable.symlink_to(sys.executable)
        with patch('agent_worker.check_runtime',return_value=(True,'')) as check, patch('builtins.print'):
            self.assertEqual(main(['--agent','codex','--mcp-python',str(executable),'--check']),0)
        self.assertEqual(check.call_args.args[2],str(executable))

    def test_uncertain_startup_chat_reuses_its_identity_after_restart(self):
        journal=Journal(self.path/'startup-state')
        args=SimpleNamespace(agent='codex',executable='',mcp_python=sys.executable,cwd=str(self.path),
            paper_id=str(uuid4()),branch='master',session_id='',title='')
        api=Mock(url='http://127.0.0.1:8766')
        api.call.side_effect=[TimeoutError('Response lost'),{'id':str(uuid4())}]
        worker=Worker(api,journal,args)
        with self.assertRaises(TimeoutError): worker.create_startup_chat()
        identity=journal.state['pending_startup']['identity']
        with patch('builtins.print'): Worker(api,journal,args).create_startup_chat()
        self.assertEqual(api.call.call_args.kwargs['identity'],identity)
        self.assertNotIn('pending_startup',journal.state)
        journal.lock_file.close()


if __name__=='__main__': unittest.main()
