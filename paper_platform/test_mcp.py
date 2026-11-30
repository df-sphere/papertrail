"""Connector and official SDK protocol tests; no real user credentials or jobs."""
import unittest
from unittest.mock import Mock
from uuid import uuid4
from mcp import Client
from mcp_server import Service, create_server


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
            result=await client.call_tool('papertrail_room_write',{'paper_id':paper,'room_id':room,'thread_id':thread,
                'body':{'action':'reply','body':'Hello'},'request_id':key})
            self.assertFalse(result.is_error,result)
            service.request.assert_called_with(f'papers/{paper}/rooms/{room}/threads/{thread}/','POST',{'action':'reply','body':'Hello'},key,None)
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
