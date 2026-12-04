"""Connector and official SDK protocol tests; no real user credentials or jobs."""
import unittest
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch
from uuid import uuid4
from mcp import Client
from mcp_server import Service, create_server, main


class CommandLineTests(unittest.TestCase):
    def test_help_and_version_need_no_dependencies_or_token(self):
        for option in ('--help', '--version'):
            result = subprocess.run([sys.executable, '-S', str(Path(__file__).with_name('mcp_server.py')), option],
                                    capture_output=True, text=True, timeout=10,
                                    env={key: value for key, value in os.environ.items() if key not in ('PAPER_API_TOKEN', 'PAPER_API_URL')})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, '')
            if option == '--help':
                for text in ('PAPER_API_URL', 'PAPER_API_TOKEN', '--token-file', '--check', 'stdin/stdout', 'SSH tunnel'):
                    self.assertIn(text, result.stdout)

    def invoke(self, args, environment, service_factory=Service):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, environment, clear=True), patch('mcp_server.Service', service_factory), \
                patch('mcp_server.create_server') as server, contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = main(args)
        return status, stdout.getvalue(), stderr.getvalue(), server

    def test_missing_token_fails_without_starting_mcp_and_keeps_stdout_empty(self):
        status, out, error, server = self.invoke([], {})
        self.assertEqual(status, 2); self.assertEqual(out, '')
        self.assertIn('PAPER_API_TOKEN', error); server.assert_not_called()

    def test_environment_is_used_and_normal_launch_preserves_stdio(self):
        status, out, error, server = self.invoke([], {'PAPER_API_URL': 'http://127.0.0.1:8888', 'PAPER_API_TOKEN': 'test-private-token'})
        self.assertEqual((status, out, error), (0, '', ''))
        configured = server.call_args.args[0]
        self.assertEqual(configured.url, 'http://127.0.0.1:8888')
        self.assertEqual(configured.token, 'test-private-token')
        server.return_value.run.assert_called_once_with(transport='stdio')

    def test_explicit_url_and_token_file_override_environment_without_logging_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'private token'
            path.write_text('file-test-secret\n', encoding='utf-8')
            status, out, error, server = self.invoke(['--url', 'https://paper.example', '--token-file', str(path)],
                {'PAPER_API_URL': 'http://127.0.0.1:8888', 'PAPER_API_TOKEN': 'environment-test-secret'})
        self.assertEqual((status, out, error), (0, '', ''))
        self.assertEqual(server.call_args.args[0].token, 'file-test-secret')
        self.assertEqual(server.call_args.args[0].url, 'https://paper.example')

    def test_unreadable_empty_or_multiline_token_file_never_falls_back_to_env(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'token'
            for contents in (None, b'', b'token-one\ntoken-two', b'\xffbad-encoding'):
                if contents is not None: path.write_bytes(contents)
                status, out, error, server = self.invoke(['--token-file', str(path)], {'PAPER_API_TOKEN': 'fallback-must-not-be-used'})
                self.assertEqual(status, 2); self.assertEqual(out, '')
                server.assert_not_called()
                self.assertNotIn('fallback-must-not-be-used', error)
                self.assertNotIn('token-one', error)

    def test_check_only_reads_and_exits_without_starting_protocol(self):
        configured = Mock()
        configured.url = 'http://127.0.0.1:8766'
        configured.request.side_effect = [{'ok': True, 'status': 200, 'data': {'identity': 'test'}},
                                          {'ok': True, 'status': 200, 'data': [{'id': 'test'}]}]
        status, out, error, server = self.invoke(['--check'], {'PAPER_API_TOKEN': 'private-test-token'}, Mock(return_value=configured))
        self.assertEqual(status, 0); self.assertEqual(error, '')
        self.assertIn('Accessible papers: 1', out); self.assertNotIn('private-test-token', out)
        self.assertEqual([call.args for call in configured.request.call_args_list], [('capabilities/',), ('papers/',)])
        server.return_value.run.assert_not_called()

    def test_check_failure_is_actionable_and_does_not_echo_server_response(self):
        for status_code in (401, 403, 500):
            configured = Mock()
            configured.request.return_value = {'ok': False, 'status': status_code, 'error': {'detail': 'private-test-token'}}
            status, out, error, server = self.invoke(['--check'], {'PAPER_API_TOKEN': 'private-test-token'}, Mock(return_value=configured))
            self.assertEqual(status, 1); self.assertEqual(out, '')
            self.assertIn(str(status_code), error); self.assertNotIn('private-test-token', error)
            server.return_value.run.assert_not_called()

    def test_missing_sdk_gives_setup_instruction_without_traceback(self):
        stderr = io.StringIO()
        with patch.dict(os.environ, {'PAPER_API_TOKEN': 'private-test-token'}), \
                patch('mcp_server.create_server', side_effect=ImportError('synthetic')), contextlib.redirect_stderr(stderr):
            self.assertEqual(main([]), 2)
        self.assertIn('setup.py', stderr.getvalue())
        self.assertNotIn('Traceback', stderr.getvalue())


class ConnectorTests(unittest.TestCase):
    def test_only_fixed_https_or_loopback_origins(self):
        for value in ('http://example.com', 'https://user:secret@example.com', 'https://example.com/path', 'https://example.com?token=x'):
            with self.assertRaises(ValueError): Service(value, 'synthetic-test-token')
        self.assertEqual(Service('https://example.com', 'synthetic-test-token').url,'https://example.com')

    def test_path_and_mutation_retry_identifiers_are_validated_before_network(self):
        client=Service('http://127.0.0.1:8766','synthetic-test-token');client.opener=Mock()
        for path in ('https://other.invalid/', '//other.invalid/', '../secret', 'papers/%2e%2e/', 'papers/../../', 'papers/\\other/'):
            with self.assertRaises(ValueError):client.request(path)
        with self.assertRaises(ValueError):client.request('papers/','POST',{})
        client.opener.open.assert_not_called()

    def test_review_task_cannot_be_replaced_by_another_task(self):
        service=Service('http://127.0.0.1:8766','synthetic-test-token')
        service.task={'paper':str(uuid4()),'id':str(uuid4()),'token':'synthetic-task-token'}
        with self.assertRaises(ValueError):service.begin_task(str(uuid4()),'Other','master','abc',False,str(uuid4()))
        with self.assertRaises(ValueError):service.resume_task(str(uuid4()),str(uuid4()))


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_overview_returns_discovery_and_account_inbox_without_claiming_work(self):
        service = Service('http://127.0.0.1:8766', 'private-fixture-token')
        service.chat_bound = False
        service.request = Mock(side_effect=lambda path: {'ok': True, 'status': 200, 'data': {'path': path}})
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result = await client.call_tool('papertrail_overview', {})
        data = result.structured_content
        self.assertEqual(data['documentation']['data']['path'], 'schema/?mcp=1')
        self.assertEqual(data['inbox']['data']['path'], 'agent-inbox/')
        self.assertEqual(data['monitoring']['terminal_check_seconds'], 60)
        self.assertFalse(data['monitoring']['idle_model_is_scheduled_by_mcp'])
        self.assertNotIn(service.token, str(data))
        self.assertTrue(all(len(call.args) == 1 for call in service.request.call_args_list))

    async def test_overview_pins_chat_branch_commit_and_returns_attached_editor_context(self):
        service = Service('http://127.0.0.1:8766', 'scoped-fixture-token')
        service.chat_bound = True
        context = {'job': {'paper_id': str(uuid4()), 'context': {
            'branch': 'alice/selected', 'base_commit': 'pinned', 'draft_id': str(uuid4()),
            'draft_snapshot': {'document': {'body': 'Unsaved source'}}}}}
        service.request = Mock(side_effect=lambda path: {'ok': True, 'status': 200,
            'data': context if path == 'chat/context/' else {'path': path}})
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result = await client.call_tool('papertrail_overview', {})
        self.assertEqual(result.structured_content['request_context']['data'], context)
        self.assertIn('branch=alice%2Fselected&commit=pinned', result.structured_content['papers']['data']['path'])
        self.assertIsNone(result.structured_content['inbox'])
        self.assertNotIn(('papers/',), [call.args for call in service.request.call_args_list])
        self.assertNotIn(('agent-inbox/',), [call.args for call in service.request.call_args_list])

    async def test_missing_chat_context_does_not_fall_back_to_master_or_other_papers(self):
        service = Service('http://127.0.0.1:8766', 'scoped-fixture-token'); service.chat_bound = True
        service.request = Mock(return_value={'ok': False, 'status': 403, 'error': {'detail': 'Revoked'}})
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result = await client.call_tool('papertrail_overview', {})
        self.assertFalse(result.structured_content['papers']['ok'])
        self.assertFalse(any(call.args[0].startswith('papers/') for call in service.request.call_args_list))

    async def test_task_overview_retains_proposed_state_and_uses_its_own_branch(self):
        service = Service('http://127.0.0.1:8766', 'account-fixture-token'); service.chat_bound = False
        service.task = {'paper': str(uuid4()), 'id': str(uuid4()), 'token': 'task-fixture-secret'}
        proposal = {'branch': 'alice/review', 'base_commit': 'base', 'state': {'title': 'Unpublished'}}
        service.request = Mock(side_effect=lambda path: {'ok': True, 'status': 200,
            'data': proposal if '/staging/' in path else {'path': path}})
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result = await client.call_tool('papertrail_overview', {})
        self.assertEqual(result.structured_content['proposal']['data'], proposal)
        self.assertIn('branch=alice%2Freview&commit=base', result.structured_content['papers']['data']['path'])
        self.assertNotIn('task-fixture-secret', str(result.structured_content))
        self.assertIsNone(result.structured_content['inbox'])

    async def test_inbox_pagination_and_paper_filter_are_discoverable_tool_arguments(self):
        service = Service('http://127.0.0.1:8766', 'fixture-token')
        service.request = Mock(return_value={'ok': True})
        paper = str(uuid4())
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result = await client.call_tool('papertrail_inbox', {'paper_id': paper, 'offset': 50})
            self.assertFalse(result.is_error)
            service.request.assert_called_with(f'agent-inbox/?paper_id={paper}&offset=50')

    async def test_inbox_claim_and_completion_preserve_request_identity(self):
        service=Service('http://127.0.0.1:8766','synthetic-test-token')
        service.request=Mock(return_value={'ok':True})
        identity, claim, key=[str(uuid4()) for _ in range(3)]
        async with Client(create_server(service),mode='legacy',read_timeout_seconds=15) as client:
            result=await client.call_tool('papertrail_inbox',{})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with('agent-inbox/')
            result=await client.call_tool('papertrail_inbox',{'action':'claim','request_id':key})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with('agent-inbox/','POST',{'action':'claim'},request_id=key)
            result=await client.call_tool('papertrail_inbox',{'action':'complete','request_id':key,
                'id':identity,'claim':claim,'body':'Answer'})
            self.assertFalse(result.is_error,result)
            self.assertEqual(service.request.call_args.args[2],{'action':'complete','id':identity,'claim':claim,'body':'Answer'})

    async def test_annotation_tool_pins_pdf_context_and_reattachment_version(self):
        service=Service('http://127.0.0.1:8766','synthetic-test-token')
        service.request=Mock(return_value={'ok':True})
        paper, thread, key = [str(uuid4()) for _ in range(3)]
        anchor={'kind':'area','page':2,'rects':[{'x':.1,'y':.2,'width':.3,'height':.1}]}
        async with Client(create_server(service),mode='legacy',read_timeout_seconds=15) as client:
            result=await client.call_tool('papertrail_annotate',{'paper_id':paper,'branch':'master','commit_id':'exact-commit',
                'anchor':anchor,'body':'Review figure','request_id':key})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with(f'papers/{paper}/discussions/','POST',{'branch':'master','commit_id':'exact-commit',
                'command':{'type':'comment','target':{'kind':'paper','id':'paper'},'anchor':anchor,'body':'Review figure'}},key,None)
            result=await client.call_tool('papertrail_annotate',{'paper_id':paper,'branch':'master','commit_id':'later',
                'anchor':anchor,'thread_id':thread,'expected_version':'read-version','request_id':key})
            self.assertFalse(result.is_error,result)
            self.assertEqual(service.request.call_args.args[2]['command']['expected_version'],'read-version')
            result=await client.call_tool('papertrail_annotate',{'paper_id':paper,'branch':'master','commit_id':'later',
                'anchor':anchor,'thread_id':thread,'request_id':key})
            self.assertTrue(result.is_error)

    async def test_personal_pending_rooms_and_reminders_forward_scoped_writes(self):
        service=Service('http://127.0.0.1:8766','synthetic-test-token')
        service.request=Mock(return_value={'ok':True})
        paper, room, thread, key = [str(uuid4()) for _ in range(4)]
        async with Client(create_server(service),mode='legacy',read_timeout_seconds=15) as client:
            result=await client.call_tool('papertrail_pending',{'paper_id':paper})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with(f'papers/{paper}/pending/?kind=&offset=0')
            result=await client.call_tool('papertrail_pending',{'paper_id':paper,'kind':'general_comment','offset':50})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with(f'papers/{paper}/pending/?kind=general_comment&offset=50')
            result=await client.call_tool('papertrail_room_write',{'paper_id':paper,'room_id':room,'reply_to':thread,
                'body':{'body':'Hello'},'request_id':key})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with(f'papers/{paper}/rooms/{room}/messages/','POST',{'body':'Hello','reply_to':thread},key,None)
            result=await client.call_tool('papertrail_reminder',{'paper_id':paper,'body':{'title':'Review'},'request_id':key})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with(f'papers/{paper}/reminders/','POST',{'title':'Review'},key,None)

    async def test_merge_paper_repair_forwards_exact_source_and_revision(self):
        service = Service('http://127.0.0.1:8766', 'synthetic-test-token')
        service.request = Mock(return_value={'ok': True})
        paper, proposal, key = str(uuid4()), str(uuid4()), str(uuid4())
        document = {'title': 'Repair', 'format': 'latex', 'body': 'Full source'}
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result = await client.call_tool('papertrail_task_action', {'paper_id': paper,
                'proposal_id': proposal, 'request_id': key, 'action': 'edit_paper',
                'expected_revision': 3, 'details': {'document': document}})
            self.assertFalse(result.is_error, result)
            service.request.assert_called_once_with(f'papers/{paper}/staging/{proposal}/', 'POST',
                {'action': 'edit_paper', 'expected_revision': 3, 'document': document}, key)

    async def test_official_client_discovers_tools_resources_and_calls_typed_tool(self):
        service=Service('http://127.0.0.1:8766','synthetic-test-token')
        service.request=Mock(return_value={'ok':True,'status':200,'data':{'synthetic':True}})
        async with Client(create_server(service), mode="legacy", read_timeout_seconds=15) as client:
            tools=await client.list_tools()
            names={tool.name for tool in tools.tools}
            self.assertIn('papertrail_stage',names);self.assertIn('papertrail_start_task',names)
            self.assertIn('papertrail_start_merge',names)
            resources=await client.list_resources()
            self.assertTrue(any(str(r.uri)=='papertrail://workflow' for r in resources.resources))
            result=await client.call_tool('papertrail_request',{'path':'papers/'})
            self.assertFalse(result.is_error,result)
            self.assertIsInstance(result.structured_content,dict)
            service.request.assert_called_once_with('papers/','GET',None,None,None)
            invalid=await client.call_tool('papertrail_stage',{'paper_id':'not-a-uuid'})
            self.assertTrue(invalid.is_error)

    async def test_merge_tool_pins_both_heads_and_returns_shared_review(self):
        service=Service('http://127.0.0.1:8766','synthetic-test-token')
        service.begin_task=Mock(return_value={'ok':True,'data':{'review_url':'http://127.0.0.1:8766/?staging=fixture'}})
        paper, key = str(uuid4()), str(uuid4())
        async with Client(create_server(service), mode='legacy', read_timeout_seconds=15) as client:
            result=await client.call_tool('papertrail_start_merge', {'paper_id':paper,
                'source_branch':'source','target_branch':'destination','source_head':'abc',
                'target_head':'def','review_first':True,'request_id':key})
            self.assertFalse(result.is_error,result)
            self.assertTrue(result.structured_content['ok'])
            service.begin_task.assert_called_once_with(paper,'Merge source into destination','destination','def',True,key,
                merge={'merge_source_branch':'source','expected_source':'abc'})


if __name__=='__main__':unittest.main()
