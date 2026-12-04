"""Real HTTP MCP requests against synthetic accounts/data; no live tokens or model calls."""
import asyncio
import base64
import hashlib
import http.client
import io
from concurrent.futures import ThreadPoolExecutor
import json
import re
import socket
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, SimpleTestCase, override_settings
from rest_framework.test import APIClient
import uvicorn

from .archive import Archive
from .auth import issue_agent
from .models import Membership
from .tests import RuntimeMixin
from .remote_mcp import RemoteMCP


@override_settings(DEBUG=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RemoteMCPTests(RuntimeMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model()
        self.root = users.objects.create_superuser('root')
        self.alice = users.objects.create_user('alice')
        self.pid = str(uuid4())
        self.first = self.seed_paper(self.root, self.pid, 'HTTP fixture')
        Membership.objects.create(paper_id=self.pid, user=self.alice, role='reviewer')
        self.agent, self.token = issue_agent(self.root, 'Root agent', [self.pid])
        self.other, self.other_token = issue_agent(self.alice, 'Alice agent', [self.pid])
        self.human = APIClient(); self.human.force_login(self.root)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        self.port = listener.getsockname()[1]
        self.origin = f'http://127.0.0.1:{self.port}'
        self.app = RemoteMCP()
        self.server = uvicorn.Server(uvicorn.Config(self.app, lifespan='on', log_level='error', access_log=False))
        self.thread = threading.Thread(target=self.server.run, kwargs={'sockets': [listener]}, daemon=True)
        self.thread.start()
        def stop():
            self.server.should_exit = True
            self.thread.join(10)
            listener.close()
            self.assertFalse(self.thread.is_alive(), 'Test HTTP server did not stop')
        self.addCleanup(stop)
        deadline = time.monotonic()+10
        while not self.server.started and time.monotonic()<deadline: time.sleep(.01)
        self.assertTrue(self.server.started)

    def rpc(self, method, params=None, *, token=None, headers=None, endpoint='/mcp'):
        payload = {'jsonrpc':'2.0', 'id':str(uuid4()), 'method':method, 'params':params or {}}
        hdr = {'Authorization':'Bearer '+(self.token if token is None else token),
               'Content-Type':'application/json', 'Accept':'application/json, text/event-stream',
               'MCP-Protocol-Version':'2025-11-25', **(headers or {})}
        req = Request(self.origin+endpoint, json.dumps(payload).encode(), hdr)
        try:
            with urlopen(req, timeout=20) as response:
                return response.status, dict(response.headers), json.load(response)
        except HTTPError as error:
            return error.code, dict(error.headers), json.loads(error.read())

    def tool(self, name, token=None, **arguments):
        status, headers, value = self.rpc('tools/call', {'name':name,'arguments':arguments}, token=token)
        self.assertEqual(status, 200, value)
        self.assertIn('no-store', headers.get('cache-control', ''))
        result = value['result']
        self.assertFalse(result.get('isError'), result)
        return result.get('structuredContent') or json.loads(result['content'][0]['text'])

    def request(self, path, method='GET', body=None, token=None, request_id=None):
        return self.tool('papertrail_request', token=token, path=path, method=method, body=body,
                         request_id=request_id or (str(uuid4()) if method!='GET' else None))

    def create(self):
        result = self.tool('papertrail_start_task', paper_id=self.pid, title='Agent draft', branch='master',
                           expected_head=self.first['id'], request_id=str(uuid4()))
        self.assertTrue(result['ok'], result)
        return result['data']

    def test_initialize_discover_tools_resources_guides_and_complete_schemas(self):
        status, _, value = self.rpc('initialize', {'protocolVersion':'2025-11-25','capabilities':{},
                                    'clientInfo':{'name':'HTTP test','version':'1'}})
        self.assertEqual(status, 200, value)
        self.assertEqual(value['result']['serverInfo']['name'], 'Papertrail')
        self.assertIn('stateless', value['result']['instructions'].lower().replace('independent','stateless'))
        names = {t['name'] for t in self.rpc('tools/list')[2]['result']['tools']}
        self.assertTrue({'papertrail_help','papertrail_stage','papertrail_editor_draft','papertrail_api_schema'} <= names)
        self.assertGreaterEqual(len(names), 16)
        resources = self.rpc('resources/list')[2]['result']['resources']
        self.assertIn('papertrail://api/catalog', [r['uri'] for r in resources])
        guide = self.rpc('resources/read', {'uri':'papertrail://guide/experiments'})[2]
        self.assertIn('reproduction', json.dumps(guide))
        catalog = self.tool('papertrail_api_schema', catalog=True)['data']
        self.assertEqual(catalog['count'], 123)
        self.assertIn('papertrail_inbox',names)
        self.assertTrue(self.tool('papertrail_inbox')['ok'])
        self.assertTrue(self.tool('papertrail_help',topic='inbox')['ok'])
        operation = self.tool('papertrail_api_schema', path='/papers/{paper_id}/staging/{proposal_id}/', method='POST')['data']
        self.assertIn('StagingCommand', operation['components']['schemas'])
        self.assertIn('Evidence', operation['components']['schemas'])
        self.assertIn('paper_id', [p['name'] for p in operation['operation']['parameters']])
        self.assertTrue(self.tool('papertrail_help', topic='editor')['ok'])
        self.assertEqual(self.rpc('tools/list', endpoint='/mcp/')[0], 200)

    def test_auth_origin_host_and_no_token_queries(self):
        for token in ('', 'invalid-fixture-token'):
            self.assertEqual(self.rpc('tools/list', token=token)[0], 401)
        self.assertEqual(self.rpc('tools/list', headers={'Origin':'https://attacker.invalid'})[0], 403)
        self.assertEqual(self.rpc('tools/list', headers={'Origin':self.origin})[0], 200)
        self.assertEqual(self.rpc('tools/list', headers={'Host':'attacker.invalid'})[0], 400)
        self.assertEqual(self.rpc('tools/list', endpoint='/mcp?token=do-not-use')[0], 400)
        self.agent.active = False; self.agent.save(update_fields=['active'])
        self.assertEqual(self.rpc('tools/list')[0], 401)

    def test_concurrent_callers_are_isolated_and_reviewer_cannot_edit(self):
        def read(token): return self.tool('papertrail_overview', token=token)['capabilities']['data']['actor']['owner_username']
        tokens = [self.token,self.other_token]*6
        with ThreadPoolExecutor(max_workers=6) as pool:
            values = list(pool.map(read, tokens))
        self.assertEqual(values, ['root','alice']*6)
        denied = self.request(f'papers/{self.pid}/staging/', 'POST',
            {'title':'Unauthorized','branch':'master','expected_head':self.first['id']}, token=self.other_token)
        self.assertEqual(denied['status'], 403)
        Membership.objects.filter(user=self.alice).delete()
        self.assertEqual(self.request(f'papers/{self.pid}/', token=self.other_token)['status'], 404)

    def test_stage_paper_section_experiment_and_human_publication(self):
        row = self.create()
        first_save = self.tool('papertrail_stage',paper_id=self.pid,proposal_id=row['id'],expected_revision=row['revision'],
            commands=[{'type':'tab','title':'Results'}],request_id=str(uuid4()))
        self.assertTrue(first_save['ok'],first_save)
        row=first_save['data']; section=next(iter(row['state']['tabs']))
        from PIL import Image
        image=io.BytesIO(); Image.new('RGB',(8,8),'blue').save(image,format='PNG')
        uploads=[]
        def file(name, data):
            digest=hashlib.sha256(data).hexdigest()
            uploads.append({'sha256':digest,'content_base64':base64.b64encode(data).decode()})
            return {'sha256':digest,'name':name}
        figure=file('fixture.png',image.getvalue())
        script={**file('plot.py',b'# Synthetic fixture; do not execute\n'),'role':'script'}
        data={**file('data.csv',b'value\n1\n'),'role':'input'}
        recipe=str(uuid4())
        evidence={'subsections':[{'id':str(uuid4()),'title':'Synthetic results','charts':[
            {'id':str(uuid4()),'title':'Fixture figure','figure':figure,'reproduction_id':recipe}],
            'tables':[{'id':str(uuid4()),'title':'Manual fixture','columns':[{'name':'Value','unit':'test'}],
                       'rows':[['1']]}]}], 'reproductions':{recipe:{'title':'Fixture recipe',
            'command':'python plot.py data.csv','environment':'Synthetic only','files':[script,data]}}}
        commands = [{'type':'paper','document':{'format':'markdown','title':'Reviewed title','body':'Reviewed text'}},
                    {'type':'experiment','title':'Narrative experiment','question':'What changed?',
                     'summary':'Synthetic fixture','conclusions':'For testing','tab_ids':[section],
                     'evidence':evidence,'uploads':uploads}]
        args = dict(paper_id=self.pid,proposal_id=row['id'],expected_revision=row['revision'],commands=commands,request_id=str(uuid4()))
        result = self.tool('papertrail_stage', **args)
        self.assertTrue(result['ok'], result); saved = result['data']
        experiment=next(iter(saved['state']['experiments']))
        self.assertEqual(saved['state']['experiments'][experiment]['tab_ids'], [section])
        self.assertEqual(Archive(self.pid).head()['id'], self.first['id'])
        self.assertEqual(self.tool('papertrail_stage', **args)['data']['revision'], saved['revision'])
        stale = self.tool('papertrail_stage', **{**args,'request_id':str(uuid4())})
        self.assertEqual(stale['status'], 409)
        ready = self.tool('papertrail_task_action',paper_id=self.pid,proposal_id=row['id'],action='submit',
                          expected_revision=saved['revision'],request_id=str(uuid4()))
        self.assertTrue(ready['ok'], ready); ready = ready['data']
        details = {'note':'Human review required','confirmed':True,'expected_head':self.first['id']}
        denied = self.tool('papertrail_task_action',paper_id=self.pid,proposal_id=row['id'],action='publish',
                          expected_revision=ready['revision'],request_id=str(uuid4()),details=details)
        self.assertEqual(denied['status'],403)
        accepted = self.human.post(f'/api/papers/{self.pid}/staging/{row["id"]}/',
            {'action':'publish','expected_revision':ready['revision'],**details}, format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(accepted.status_code,200,accepted.content)
        self.assertEqual(Archive(self.pid).head()['state']['experiments'][experiment]['title'],'Narrative experiment')
        downloaded=self.request(f'papers/{self.pid}/artifacts/{figure["sha256"]}/')['data']
        self.assertEqual(base64.b64decode(downloaded['content_base64']),image.getvalue())

    def test_body_limit_and_invalid_tool_paths_are_rejected(self):
        connection=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
        try:
            connection.putrequest('POST','/mcp')
            for name,value in {'Authorization':'Bearer '+self.token,'Content-Type':'application/json',
                               'Content-Length':str(18*1024*1024)}.items():
                connection.putheader(name,value)
            connection.endheaders()
            response=connection.getresponse()
            self.assertEqual(response.status,413,response.read())
        finally:
            connection.close()
        status,_,result=self.rpc('tools/call',{'name':'papertrail_request','arguments':{'path':'https://attacker.invalid/'}})
        self.assertEqual(status,200)
        self.assertTrue(result['result']['isError'])

    def test_comments_on_master_without_content_commit_and_general_rooms(self):
        path = f'papers/{self.pid}/discussions/'
        body = {'branch':'master','commit_id':self.first['id'],'command':{'type':'comment','body':'Reviewer note',
            'target':{'kind':'paper','id':'paper'},'recipient':{'kind':'general'}}}
        result = self.request(path,'POST',body,token=self.other_token)
        self.assertTrue(result['ok'], result)
        self.assertEqual(Archive(self.pid).head()['id'], self.first['id'])
        pending = self.tool('papertrail_pending',paper_id=self.pid,kind='general_comment')
        self.assertIn('Reviewer note', json.dumps(pending))
        room = self.tool('papertrail_room_write',paper_id=self.pid,body={'title':'Lab','description':'Laboratory methods'},request_id=str(uuid4()))
        self.assertTrue(room['ok'],room)
        posted = self.tool('papertrail_room_write',paper_id=self.pid,room_id=room['data']['id'],
            body={'body':'Shared conversation'},request_id=str(uuid4()))
        self.assertTrue(posted['ok'],posted)
        room_path=f"papers/{self.pid}/rooms/{room['data']['id']}/"
        self.assertEqual(self.request(room_path+'messages/',token=self.other_token)['status'],404)
        wanted=self.request(room_path+'access-requests/','POST',{'note':'Include Alice'},token=self.other_token)
        self.assertTrue(wanted['ok'],wanted)
        for token in (self.token,self.other_token):
            self.assertEqual(self.tool('papertrail_pending',paper_id=self.pid,kind='room_access',token=token)['data']['total'],1)
        decision=self.request(room_path+'access-requests/'+wanted['data']['id']+'/',
            'POST',{'action':'approve','expected_revision':1})
        self.assertTrue(decision['ok'],decision)
        upload=self.request(room_path+'attachments/','POST',{'name':'input.csv','content_base64':'eCx5CjEsMgo='})
        # Explicit UTF-8 CSV bytes round-trip through the generic binary MCP response.
        import base64
        if not upload['ok']:
            self.fail(upload)
        follow=self.tool('papertrail_room_write',paper_id=self.pid,room_id=room['data']['id'],
            body={'body':'@alice please inspect','attachment_ids':[upload['data']['id']]},
            reply_to=posted['data']['id'],request_id=str(uuid4()))
        self.assertTrue(follow['ok'],follow)
        self.assertEqual(follow['data']['reply_to']['id'],posted['data']['id'])
        self.assertTrue(self.request(room_path+'members/','POST',{'agent_id':str(self.other.pk)})['ok'])
        downloaded=self.request(room_path+'attachments/'+upload['data']['id']+'/',token=self.other_token)
        self.assertTrue(downloaded['ok'],downloaded)
        self.assertEqual(downloaded['data']['media_type'],'text/csv')
        self.assertTrue(base64.b64decode(downloaded['data']['content_base64']))
        tagged=self.tool('papertrail_rooms',paper_id=self.pid,room_id=room['data']['id'],tagged=True,token=self.other_token)
        self.assertEqual([m['id'] for m in tagged['data']['items']],[follow['data']['id']])

    def test_scoped_task_credential_can_discover_but_cannot_publish_or_escape(self):
        row = self.create(); sibling = self.create()
        credential = self.request(f'papers/{self.pid}/staging/{row["id"]}/credential/', 'POST', {})
        self.assertTrue(credential['ok'],credential); token=credential['data']['token']
        self.assertTrue(self.tool('papertrail_help',topic='staging',token=token)['ok'])
        self.assertEqual(self.request(f'papers/{self.pid}/staging/{sibling["id"]}/',token=token)['status'],403)
        self.assertEqual(self.request(f'papers/{self.pid}/changes/','POST',{},token=token)['status'],403)
        self.assertEqual(self.request(f'agents/{self.agent.pk}/permissions/','PATCH',{'permissions':{'publish':'allowed'}})['status'],403)

    def test_private_chat_and_request_scoped_editor_buffer(self):
        service, instance = str(uuid4()), str(uuid4())
        registered = self.request('chat/services/','POST',{'id':service,'instance':instance,'provider':'codex',
            'label':'Test only','machine':'fixture','working_directory':'/tmp','runtime_ready':True})
        self.assertTrue(registered['ok'],registered)
        base=f'/api/papers/{self.pid}/'
        chat = self.human.post(base+'chat/',{'service_id':service,'branch':'master'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        def claim(): return self.request(f'chat/services/{service}/claim/','POST',{'instance':instance})['data']['job']
        job = claim()
        session=self.request(f'chat/jobs/{job["id"]}/','POST',{'instance':instance,'claim':job['claim'],
            'action':'session','session_id':str(uuid4()),'event_id':str(uuid4())})
        self.assertTrue(session['ok'],session)
        completed = self.request(f'chat/jobs/{job["id"]}/','POST',{'instance':instance,'claim':job['claim'],
            'action':'complete','event_id':str(uuid4()),'body':'Fixture ready'})
        self.assertTrue(completed['ok'],completed)
        path = f'papers/{self.pid}/chat/{chat["id"]}/'
        self.assertTrue(self.request(path)['ok'])
        self.assertEqual(self.request(path,token=self.other_token)['status'],404)
        same_owner, secret=issue_agent(self.root,'Sibling',[self.pid])
        self.assertEqual(self.request(path,token=secret)['status'],404)
        self.assertEqual(self.request(path+'messages/','POST',{'body':'Impersonated human'})['status'],403)
        payload={'document':{'format':'latex','title':'Working','body':'\\broken{'},'compile_error':'Unclosed brace'}
        draft=self.human.post(base+'drafts/',{'kind':'paper','branch':'master','base_commit':self.first['id'],'payload':payload},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        asked=self.human.post(base+f'chat/{chat["id"]}/messages/',{'body':'Fix the draft','context':{'branch':'master',
            'base_commit':self.first['id'],'draft_id':draft['id'],'draft_revision':1}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(asked.status_code,201,asked.content)
        job=claim(); token=job['token']
        self.assertEqual(self.tool('papertrail_chat_context',token=token)['data']['job']['paper_id'],self.pid)
        self.assertTrue(self.tool('papertrail_editor_draft',paper_id=self.pid,draft_id=draft['id'],token=token)['ok'])
        payload['document']['body']='\\section{Fixed}'
        result=self.tool('papertrail_editor_draft',paper_id=self.pid,draft_id=draft['id'],token=token,
            payload=payload,expected_revision=1,request_id=str(uuid4()))
        self.assertTrue(result['ok'],result)
        self.assertEqual(self.human.get(base+f'drafts/{draft["id"]}/').json()['payload']['document']['body'],'\\section{Fixed}')
        self.assertEqual(self.request(f'papers/{self.pid}/changes/','POST',{},token=token)['status'],403)
        self.assertEqual(Archive(self.pid).head()['id'],self.first['id'])

    def test_official_sdk_client_over_http(self):
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client
        import httpx2
        async def check():
            async with httpx2.AsyncClient(headers={'Authorization':'Bearer '+self.token}) as http:
                for mode in ('legacy','auto'):
                    async with Client(streamable_http_client(self.origin+'/mcp',http_client=http), mode=mode) as client:
                        names={t.name for t in (await client.list_tools()).tools}
                        self.assertIn('papertrail_help',names)
                        result=await client.call_tool('papertrail_overview',{})
                        self.assertFalse(result.is_error, result)
        asyncio.run(check())


class DiscoveryContractTests(SimpleTestCase):
    def test_all_guides_catalog_and_monitoring_are_discoverable_from_metadata(self):
        from .mcp_discovery import GUIDES, describe
        metadata = describe({'mcp': '1'}, 'https://paper.example')
        complete = describe({'topic': 'all'}, 'https://paper.example')
        self.assertEqual(set(complete['guides']), set(GUIDES))
        self.assertEqual(metadata['all_guides']['arguments'], {'topic': 'all'})
        self.assertEqual(metadata['context_guide']['arguments'], {'topic': 'context'})
        self.assertEqual(metadata['operation_count'], describe({'catalog': '1'}, '')['count'])
        self.assertEqual(metadata['monitoring']['worker_idle_poll_seconds'], 2)
        self.assertEqual(metadata['monitoring']['worker_heartbeat_seconds'], 5)
        self.assertFalse(metadata['monitoring']['idle_model_is_scheduled_by_mcp'])
        for detail in ('discussions/', 'staging/', 'papertrail_editor_draft', 'next_offset', 'review', 'every60 seconds'):
            self.assertIn(detail, GUIDES['context']['instructions'])
        # The complete guide response is independent, not a mutable global view.
        complete['guides']['context']['paths'].clear()
        self.assertTrue(GUIDES['context']['paths'])

    def test_every_api_route_and_method_is_discoverable_with_valid_guides_and_refs(self):
        from config.urls import urlpatterns
        from .schema import SCHEMA
        from .mcp_discovery import GUIDES, describe
        for route in urlpatterns:
            path=str(route.pattern)
            if not path.startswith('api/'): continue
            path='/'+re.sub(r'<[^:>]+:([^>]+)>',r'{\1}',path[4:])
            self.assertIn(path,SCHEMA['paths'])
            cls=getattr(route.callback,'cls',None)
            methods=set(cls.http_method_names)-{'head','options'} if cls else set(SCHEMA['paths'][path])-{'parameters'}
            self.assertTrue(methods <= set(SCHEMA['paths'][path]),path)
            for method in methods:
                selected=describe({'path':path,'method':method},'https://paper.example')
                self.assertIn('operation',selected)
        for guide in GUIDES.values():
            for path in guide['paths']: self.assertIn(path,SCHEMA['paths'])
        meta=describe({'mcp':'1'},'https://paper.example')
        self.assertEqual(meta['url'],'https://paper.example/mcp')
        self.assertFalse(meta['local_adapter_required'])
