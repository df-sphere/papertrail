import copy
import io
import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, SimpleTestCase, override_settings
from rest_framework.test import APIClient
from .archive import Archive, ArchiveError, Conflict, initial_state, immutable_write, fingerprint
from .auth import issue_agent
from .models import Membership, Paper, Agent


class RuntimeMixin:
    def seed_paper(self, user, paper_id, title):
        """Legacy/local fixture; repository onboarding has its own integration tests."""
        actor = {'id': f'human:{user.pk}', 'kind': 'human', 'label': user.get_full_name() or user.username,
                 'deletion_admin': user.username == 'root' and user.is_superuser}
        record = Archive(paper_id).publish(None, str(uuid4()), actor, 'Created paper workspace',
                                           {'type': 'create'}, initial_state(title))
        Membership.objects.create(paper_id=paper_id, user=user, role='owner')
        from .views import index_record
        index_record(record)
        return record

    def setUp(self):
        super().setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # Share only immutable compiler assets; tests must never hold the live
        # service's compile lock or write to its LaTeX installation.
        from . import latex
        test_latex = Path(self.temp.name) / 'latex'
        test_latex.mkdir()
        for name in ('bin', 'cache'):
            (test_latex / name).symlink_to(latex.ROOT / name)
        compiler_root = patch.object(latex, 'ROOT', test_latex)
        compiler_root.start()
        self.addCleanup(compiler_root.stop)
        self.override = override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'common', PRIVATE_ROOT=Path(self.temp.name)/'private')
        self.override.enable()
        self.addCleanup(self.override.disable)


class ArchiveTests(RuntimeMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.archive = Archive(str(uuid4()))
        self.actor = {'id': 'human:1', 'kind': 'human', 'label': 'Alice', 'deletion_admin': False}
        self.first = self.archive.publish(None,str(uuid4()),self.actor,'Start',{'type':'create'},initial_state('Unrelated narrative paper'))

    def change(self, command, **kwargs):
        return self.archive.publish(kwargs.get('expected',self.archive.head()['id']),kwargs.get('key',str(uuid4())),self.actor,'Review note',command)

    def test_append_only_and_atomic_publication(self):
        original = {p:p.read_bytes() for p in (self.archive.path/'commits').glob('*.json')}
        accepted = self.change({'type':'comment','body':'A durable note'})
        self.assertEqual(len(self.archive.records()),2)
        for path,data in original.items():
            self.assertEqual(path.read_bytes(),data)
            with self.assertRaises(Conflict): immutable_write(path,b'replacement')
        with patch('workspace.archive.os.link',side_effect=OSError('injected publication failure')):
            with self.assertRaises(OSError): self.change({'type':'comment','body':'not accepted'})
        self.assertEqual(self.archive.head()['id'],accepted['id'])
        self.assertEqual(len(self.archive.head()['state']['threads']),1)
        self.assertFalse(list((self.archive.path/'commits').glob('.pending-*')))

    def test_two_writers_append_both_comments_without_rebasing(self):
        barrier=Barrier(2)
        def writer(body):
            barrier.wait()
            try: return self.change({'type':'comment','body':body},expected=self.first['id'])
            except Conflict: return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(writer,['Human note','Agent note']))
        self.assertEqual(sum(x is not None for x in results),2)
        records = self.archive.records()
        self.assertEqual(len(records), 3)
        self.assertEqual(records[2]['parent'], records[1]['id'])
        bodies=[t['comments'][0]['body'] for t in self.archive.head()['state']['threads'].values()]
        self.assertCountEqual(bodies,['Human note','Agent note'])

    def test_idempotency_and_conflicting_reuse(self):
        key=str(uuid4()); command={'type':'comment','body':'Once'}
        result=self.change(command,key=key)
        self.assertEqual(self.change(command,key=key,expected=self.first['id'])['id'],result['id'])
        self.assertEqual(len(self.archive.records()),2)
        with self.assertRaises(Conflict): self.change({'type':'comment','body':'Different'},key=key)

    def test_history_and_deleted_records_survive(self):
        result=self.change({'type':'experiment','title':'Evidence','question':'Narrative only'})
        ex=next(iter(result['state']['experiments']))
        with self.assertRaises(ArchiveError): self.change({'type':'delete','kind':'experiment','id':ex,'reason':'Mistake'})
        actor={**self.actor,'deletion_admin':True}
        deleted=self.archive.publish(result['id'],str(uuid4()),actor,'Remove mistaken record',{'type':'delete','kind':'experiment','id':ex,'reason':'Mistake'})
        self.assertIn('deleted',deleted['state']['experiments'][ex])
        self.assertNotIn('deleted',self.archive.records()[1]['state']['experiments'][ex])

    def test_rebuild_identical_git_after_index_loss(self):
        self.change({'type':'comment','body':'Keep me'})
        expected=self.archive.head()
        shutil.rmtree(self.archive.private/f'{self.archive.paper_id}.git')
        self.archive.rebuild_git()
        self.assertEqual(self.archive.head(),expected)
        self.change({'type':'task','title':'Next task'})
        self.assertEqual(self.archive.head()['parent'],expected['id'])

    def test_export_restore_and_repeated_import(self):
        data=b'%PDF-1.4\n synthetic test fixture\n%%EOF'; digest=fingerprint(data)
        immutable_write(self.archive.path/'artifacts'/digest,data)
        self.change({'type':'manuscript','artifact':{'sha256':digest,'size':len(data),'name':'example.pdf','media_type':'application/pdf'}})
        self.change({'type':'comment','body':'Attached to this exact PDF'})
        bundle=self.archive.export()
        root=Path(self.temp.name)/'recovered'
        with override_settings(ARCHIVE_ROOT=root/'common',PRIVATE_ROOT=root/'private'):
            self.assertEqual(Archive.restore_bundle(bundle,dry_run=True)['id'],bundle['records'][-1]['id'])
            self.assertFalse((settings.ARCHIVE_ROOT/'papers'/self.archive.paper_id).exists())
            restored=Archive.restore_bundle(bundle)
            self.assertEqual(restored['id'],bundle['records'][-1]['id'])
            self.assertEqual(Archive.restore_bundle(bundle)['id'],restored['id'])
            self.assertEqual(Archive(self.archive.paper_id).export(),bundle)
            broken=copy.deepcopy(bundle); broken['records'][-1]['note']='changed'
            with self.assertRaises(ArchiveError): Archive.restore_bundle(broken)
            self.assertEqual(Archive(self.archive.paper_id).head()['id'],restored['id'])

    def test_reject_corruption_and_symlink(self):
        bundle=self.archive.export();bundle['records'][0]['state']['title']='Tampered'
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'other'):
            with self.assertRaises(ArchiveError): Archive.restore_bundle(bundle)
            self.assertFalse((settings.ARCHIVE_ROOT/'papers'/self.archive.paper_id).exists())
        with self.assertRaises(ArchiveError): Archive('../../outside')
        outside=Path(self.temp.name)/'outside';outside.mkdir()
        (self.archive.path/'artifacts').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(ArchiveError): Archive(self.archive.paper_id)

    def test_null_metrics_preserved_and_bad_values_rejected(self):
        metric={k:'test' for k in ('name','unit','reference','group','aggregation','run_id')};metric['value']=None
        r=self.change({'type':'experiment','title':'Missing data','question':'What is known?','metrics':[metric]})
        self.assertIsNone(next(iter(r['state']['experiments'].values()))['metrics'][0]['value'])
        for value in [True,float('nan'),float('inf'),'0']:
            with self.assertRaises((ArchiveError,ValueError)): self.change({'type':'experiment','title':'Bad','question':'Bad','metrics':[{**metric,'value':value}]})
        with self.assertRaises(ArchiveError): self.change({'type':'experiment','title':'Bad','question':'Bad','metrics':[None]})


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class APITests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        User=get_user_model()
        self.alice=User.objects.create_user(username='alice',password='test-password-823',first_name='Alice')
        self.bob=User.objects.create_user(username='bob',password='test-password-823',first_name='Bob')
        self.root=User.objects.create_user(username='root',password='test-password-823',is_superuser=True)
        self.client=APIClient();self.client.force_login(self.alice)
        self.pid=str(uuid4())
        self.master_initial=self.seed_paper(self.alice, self.pid, 'A generic paper')
        self.initial=self.client.post(f'/api/papers/{self.pid}/branches/',{'name':'draft','from_branch':'master','base_commit':self.master_initial['id'],'expected_head':self.master_initial['id'],'note':'Prepare an independent working branch'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        Membership.objects.create(paper_id=self.pid,user=self.bob,role='reviewer')
        self.agent,self.token=issue_agent(self.alice,'ResearchAgent',[self.pid])
        self.agent_client=APIClient();self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+self.token)

    def post(self,command,client=None,head=None,key=None,branch='draft'):
        return (client or self.client).post(f'/api/papers/{self.pid}/changes/',{'branch':branch,'expected_head':head or Archive(self.pid).head(branch)['id'],'note':'Review change','command':command},format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def test_human_agent_reply_preserves_intervening_comments(self):
        human=self.post({'type':'comment','body':'Human question'})
        thread=next(iter(human.json()['discussion']['threads']))
        reply=self.post({'type':'comment','thread_id':thread,'body':'Agent answer','actor':{'label':'root'}},self.agent_client,head=self.initial['id'])
        self.assertEqual(reply.status_code,200,reply.content)
        comments=self.client.get(f'/api/papers/{self.pid}/discussions/?branch=draft').json()['threads'][thread]['comments']
        self.assertEqual([x['actor']['label'] for x in comments],['Alice','ResearchAgent (Alice)'])
        self.assertEqual(len(Archive(self.pid).records()),2)

    def test_token_scope_revocation_expiry_and_owner_disabled(self):
        other=str(uuid4());Membership.objects.create(paper_id=other,user=self.alice,role='owner')
        self.assertEqual(self.agent_client.get(f'/api/papers/{other}/').status_code,404)
        self.assertEqual(self.agent_client.post('/api/agents/',{},format='json').status_code,403)
        self.assertEqual(self.agent_client.get('/api/papers/').status_code,200)
        self.alice.is_active=False;self.alice.save()
        self.assertEqual(self.agent_client.get('/api/papers/').status_code,401)
        self.alice.is_active=True;self.alice.save()
        from django.utils import timezone
        self.agent.expires_at=timezone.now();self.agent.save()
        self.assertEqual(self.agent_client.get('/api/papers/').status_code,401)
        response=self.client.post(f'/api/agents/{self.agent.id}/revoke/',{},format='json')
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.agent_client.get('/api/papers/').status_code,401)

    def test_reviewer_permissions_and_membership(self):
        reviewer=APIClient();reviewer.force_login(self.bob)
        self.assertEqual(self.post({'type':'comment','body':'Review'},reviewer).status_code,200)
        self.assertEqual(self.post({'type':'metadata','title':'Rewrite'},reviewer).status_code,403)
        self.assertEqual(reviewer.post(f'/api/papers/{self.pid}/members/',{'username':'bob','role':'editor'},format='json').status_code,403)
        self.assertEqual(self.client.post(f'/api/papers/{self.pid}/members/',{'username':'bob','role':'editor'},format='json').status_code,403)
        Membership.objects.create(paper_id=self.pid,user=self.root,role='owner')
        administrator=APIClient();administrator.force_login(self.root)
        self.assertEqual(administrator.post(f'/api/papers/{self.pid}/members/',{'username':'bob','role':'editor'},format='json').status_code,200)
        self.assertEqual(self.post({'type':'metadata','title':'Other creator'},reviewer).status_code,403)
        head = Archive(self.pid).head('draft')
        fork = reviewer.post(f'/api/papers/{self.pid}/branches/', {'name': 'bob', 'from_branch': 'draft', 'base_commit': head['id'], 'expected_head': head['id'], 'note': 'Own edits'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code, 201, fork.content)
        self.assertEqual(self.post({'type':'metadata','title':'Allowed'},reviewer,branch='bob').status_code,200)

    def test_only_human_root_tombstones(self):
        response=self.post({'type':'comment','body':'Retained evidence'})
        thread=next(iter(response.json()['discussion']['threads']))
        command={'type':'delete','kind':'comment','id':thread,'reason':'Duplicate'}
        self.assertEqual(self.post(command).status_code,403)
        Membership.objects.create(paper_id=self.pid,user=self.root,role='owner')
        _,token=issue_agent(self.root,'RootAgent',[self.pid]);root_agent=APIClient();root_agent.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.post(command,root_agent).status_code,403)
        root_client=APIClient();root_client.force_login(self.root)
        deleted=self.post(command,root_client)
        self.assertEqual(deleted.status_code,200)
        from .discussions import export
        values=export(Archive(self.pid))['events']
        self.assertNotIn('deleted',values[0]['thread'])
        self.assertTrue(values[-1]['thread']['deleted'])

    def test_historical_snapshot_consistent(self):
        self.post({'type':'task','title':'New task'})
        self.post({'type':'metadata','title':'Changed title'})
        old=self.client.get(f'/api/papers/{self.pid}/?branch=draft&commit={self.initial["id"]}').json()
        self.assertEqual(old['state']['title'],'A generic paper')
        self.assertEqual(old['state']['tasks'],{})
        self.assertNotEqual(old['current_head'],old['id'])

    def test_pdf_validation_permissions_and_original_anchor(self):
        def upload(data):
            return self.client.post(f'/api/papers/{self.pid}/manuscript/',{'branch':'draft','expected_head':Archive(self.pid).head('draft')['id'],'note':'Manuscript revision','file':SimpleUploadedFile('paper.pdf',data,content_type='application/pdf')},format='multipart',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(upload(b'not pdf').status_code,400)
        first=upload(b'%PDF-1.4\nexample-one\n%%EOF');self.assertEqual(first.status_code,200,first.content)
        digest=first.json()['state']['manuscript']['sha256']
        comment=self.post({'type':'comment','body':'Comment on first PDF'})
        self.assertEqual(upload(b'%PDF-1.4\nexample-two\n%%EOF').status_code,200)
        thread=next(iter(self.client.get(f'/api/papers/{self.pid}/discussions/?branch=draft').json()['threads'].values()))
        self.assertEqual(thread['target']['paper_version'],digest)
        self.assertEqual(self.client.get(f'/api/papers/{self.pid}/artifacts/{digest}/').status_code,200)
        self.assertEqual(APIClient().get(f'/api/papers/{self.pid}/artifacts/{digest}/').status_code,401)
        self.assertEqual(self.post({'type':'manuscript','artifact':{'sha256':'../outside'}}).status_code,400)

    def test_index_failure_does_not_lose_acknowledged_write(self):
        Membership.objects.create(paper_id=self.pid,user=self.root,role='owner')
        root_client=APIClient();root_client.force_login(self.root)
        with patch('workspace.views.index_record',side_effect=RuntimeError('injected index failure')):
            with self.assertLogs('workspace.views',level='ERROR'):
                response=self.post({'type':'metadata','title':'Still visible'},root_client,branch='master')
        self.assertEqual(response.status_code,200)
        Paper.objects.all().delete()
        self.assertEqual(self.client.get('/api/papers/').json()[0]['head'],response.json()['id'])
        call_command('rebuild_index',stdout=io.StringIO())
        self.assertEqual(Paper.objects.get(pk=self.pid).head,response.json()['id'])
        self.assertEqual(Membership.objects.filter(paper_id=self.pid).count(),3)

    def test_export_excludes_credentials_and_private_security_state(self):
        exported=self.client.get(f'/api/papers/{self.pid}/export/').json()
        raw=json.dumps(exported)
        self.assertNotIn(self.token,raw)
        self.assertNotIn(self.alice.password,raw)
        self.assertNotIn('memberships',raw)
        self.assertEqual(exported['records'][-1]['id'],self.initial['id'])

    def test_profile_rename_preserves_old_attribution_and_password_revokes(self):
        first=self.post({'type':'comment','body':'Original author'},self.agent_client).json()
        response=self.client.patch('/api/account/',{'current_password':'test-password-823','name':'Alice renamed','password':'fresh-long-password-638'},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertFalse(Agent.objects.get(pk=self.agent.id).active)
        self.assertEqual(self.agent_client.get('/api/papers/').status_code,401)
        from .discussions import export
        self.assertEqual(export(Archive(self.pid))['events'][-1]['thread']['comments'][0]['actor']['label'],'ResearchAgent (Alice)')
        self.assertEqual(first['event']['thread']['comments'][0]['actor']['label'],'ResearchAgent (Alice)')

    def test_cursor_and_idempotent_api_retry(self):
        key=str(uuid4());command={'type':'task','title':'One task'}
        first=self.post(command,key=key)
        second=self.post(command,key=key,head=self.initial['id'])
        self.assertEqual(first.json()['id'],second.json()['id'])
        history=self.agent_client.get(f'/api/papers/{self.pid}/history/?after={self.initial["sequence"]}').json()
        self.assertEqual(len(history['items']),1)
        self.assertEqual(history['items'][0]['actor']['label'],'Alice')
        self.assertNotIn('state',history['items'][0])

    def test_existing_history_cannot_be_claimed_after_security_state_loss(self):
        Membership.objects.filter(paper_id=self.pid).delete()
        response=self.client.post('/api/papers/',{'id':self.pid,'title':'Claim history'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,403)
        self.assertEqual(Membership.objects.filter(paper_id=self.pid).count(),0)

    def test_api_contract_and_security_headers(self):
        response=self.agent_client.get('/api/schema/')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['openapi'],'3.1.0')
        self.assertIn('/papers/{paper_id}/changes/',response.json()['paths'])
        self.assertIn("script-src 'self'",response['Content-Security-Policy'])
        self.assertEqual(response['Cache-Control'],'private, no-store')

    def test_demo_prefill_is_explicit_local_and_never_returns_other_secrets(self):
        root=Path(self.temp.name)
        (root/'demo-access.json').write_text(json.dumps({'alice':'test-password-823','root':'private-admin-secret','agents':{'agent':'private-agent-token'}}))
        anonymous=APIClient()
        with override_settings(DEBUG=True,DEMO_LOGIN=True,RUNTIME=root):
            response=anonymous.get('/api/session/')
            self.assertEqual(response.json()['demo_login'],{'username':'alice','password':'test-password-823'})
            self.assertNotIn('private-',response.content.decode())
            self.assertEqual(response['Cache-Control'],'private, no-store')
            self.assertIsNone(anonymous.get('/api/session/',REMOTE_ADDR='203.0.113.9').json()['demo_login'])
            self.assertIsNone(self.client.get('/api/session/').json()['demo_login'])
            with override_settings(DEBUG=False):
                self.assertIsNone(anonymous.get('/api/session/').json()['demo_login'])
            with override_settings(DEMO_LOGIN=False):
                self.assertIsNone(anonymous.get('/api/session/').json()['demo_login'])
            self.alice.set_password('changed-password-849');self.alice.save()
            self.assertIsNone(anonymous.get('/api/session/').json()['demo_login'])

    def test_malformed_envelopes_fail_cleanly(self):
        self.client.force_login(self.root)
        response=self.client.post('/api/papers/',b'{"title":"Invalid","value":1e999}',content_type='application/json')
        self.assertEqual(response.status_code,400)
        response=self.client.post('/api/papers/',[],format='json')
        self.assertEqual(response.status_code,400)
        self.client.force_login(self.alice)
        response=self.post({'type':'experiment','title':'Invalid','question':'Invalid','metrics':[42]})
        self.assertEqual(response.status_code,400)
        self.client.force_login(self.root)
        self.assertEqual(self.client.post('/api/papers/',{'id':'../../escape','title':'Invalid'},format='json').status_code,400)

    def test_login_csrf_throttle_and_private_data(self):
        client=APIClient(enforce_csrf_checks=True)
        self.assertEqual(client.get('/api/papers/').status_code,401)
        body={'username':'alice','password':'test-password-823'}
        self.assertEqual(client.post('/api/login/',body,format='json').status_code,403)
        token=client.get('/api/session/').json()['csrf']
        response=client.post('/api/login/',body,format='json',HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(client.get('/api/papers/').status_code,200)
        token=client.get('/api/session/').json()['csrf']
        self.assertEqual(client.post('/api/logout/',{},format='json',HTTP_X_CSRFTOKEN=token).status_code,200)
        for _ in range(8):
            response=client.post('/api/login/',{**body,'password':'wrong'},format='json',HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code,401)
        self.assertEqual(client.post('/api/login/',body,format='json',HTTP_X_CSRFTOKEN=token).status_code,429)
