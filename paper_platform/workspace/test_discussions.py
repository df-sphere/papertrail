import copy
import json
import subprocess
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from .archive import Archive, Conflict, branch_heads
from .auth import issue_agent
from .discussions import ensure_migrated, export, read, restore, write
from .models import DiscussionEvent, DiscussionLog, Membership
from .tests import RuntimeMixin
from . import upstream


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DiscussionTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model()
        self.root = users.objects.create_superuser('root')
        self.alice = users.objects.create_user('alice')
        self.bob = users.objects.create_user('bob')
        self.pid = str(uuid4())
        self.first = self.seed_paper(self.root, self.pid, 'Comment paper')
        Membership.objects.create(paper_id=self.pid, user=self.alice, role='editor')
        Membership.objects.create(paper_id=self.pid, user=self.bob, role='reviewer')
        self.root_client = APIClient(); self.root_client.force_login(self.root)
        self.alice_client = APIClient(); self.alice_client.force_login(self.alice)
        self.bob_client = APIClient(); self.bob_client.force_login(self.bob)
        self.agent, token = issue_agent(self.alice, 'Writer', [self.pid])
        self.agent_client = APIClient(); self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.archive = Archive(self.pid)
        self.url = f'/api/papers/{self.pid}/'

    def post(self, command, client=None, branch='master', commit=None, key=None):
        return (client or self.alice_client).post(self.url+'discussions/', {
            'branch':branch, 'commit_id':commit or self.first['id'], 'command':command},
            format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def get(self, branch='master', commit=None):
        response = self.alice_client.get(self.url+f'discussions/?branch={branch}'+(f'&commit={commit}' if commit else ''))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def change(self, title, expected=None):
        response = self.root_client.post(self.url+'changes/', {'branch':'master', 'expected_head':expected or self.first['id'],
            'note':'Content update', 'command':{'type':'metadata','title':title}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_all_participants_comment_on_master_without_content_permission_or_head_changes(self):
        before = self.archive.export()
        for client in (self.alice_client, self.bob_client, self.agent_client, self.root_client):
            result = self.post({'type':'comment','body':'Please review'}, client)
            self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(len(self.get()['threads']), 4)
        self.assertEqual(self.archive.export(), before)
        for client in (self.alice_client,self.bob_client,self.agent_client):
            forbidden = client.post(self.url+'changes/', {'branch':'master','expected_head':self.first['id'],
                'note':'Forbidden','command':{'type':'metadata','title':'No'}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(forbidden.status_code, 403)

    def test_comments_retain_anchor_across_content_edits_and_allow_old_commit_review(self):
        result = self.post({'type':'comment','body':'Add error bars'}).json()
        tid = result['event']['thread']['id']
        second = self.change('Revised')
        self.assertEqual(second['parent'], self.first['id'])
        self.assertEqual(second['state']['threads'], {})
        self.assertEqual(self.get()['threads'][tid]['commit_id'], self.first['id'])
        self.assertEqual(self.post({'type':'comment','body':'Still reviewing the old version'}).status_code, 200)
        self.assertEqual(self.archive.head()['id'], second['id'])
        self.assertEqual(len(self.get(commit=self.first['id'])['threads']), 2)

    def test_resolve_reopen_delete_history_and_retry_preserve_author_and_recipients(self):
        key = str(uuid4()); cmd = {'type':'comment','body':'For Bob','recipient':{'kind':'user','id':f'human:{self.bob.pk}'}}
        result = self.post(cmd,key=key).json(); event = result['event']; tid = event['thread']['id']
        self.bob.username = 'new_bob'; self.bob.save()
        self.assertEqual(self.post(cmd,key=key).json()['event'], event)
        self.assertEqual(self.post({**cmd,'body':'Different'},key=key).status_code, 409)
        self.assertEqual(self.post({'type':'comment','thread_id':tid,'body':'Answer'}, self.agent_client).status_code, 200)
        self.assertEqual(self.post({'type':'resolve','id':tid,'resolved':True,'expected_version':event['id']}).status_code, 409)
        self.assertEqual(self.post({'type':'resolve','id':tid,'resolved':True}).status_code, 200)
        self.assertTrue(self.get()['threads'][tid]['resolved'])
        self.assertEqual(self.post({'type':'resolve','id':tid,'resolved':False}).status_code, 200)
        self.assertFalse(self.get()['threads'][tid]['resolved'])
        self.assertEqual(self.post({'type':'delete','kind':'comment','id':tid,'reason':'Duplicate'}).status_code, 403)
        self.assertEqual(self.post({'type':'delete','kind':'comment','id':tid,'reason':'Duplicate'},self.root_client).status_code, 200)
        self.assertTrue(self.get()['threads'][tid]['deleted'])
        values = export(self.archive)['events']
        self.assertEqual(len(values), 5)
        self.assertEqual(values[0]['thread']['comments'][0]['recipient']['username'], 'bob')
        self.assertEqual(values[1]['thread']['comments'][-1]['actor']['name'], 'Writer')
        self.assertEqual(len(self.archive.records()), 1)

    def test_comment_scope_checks_commit_branch_target_and_membership(self):
        outsider = get_user_model().objects.create_user('outsider')
        client = APIClient(); client.force_login(outsider)
        self.assertEqual(self.post({'type':'comment','body':'No'}, client).status_code,404)
        self.assertEqual(self.post({'type':'comment','body':'No'}, APIClient()).status_code,401)
        for fields in ({'commit':'f'*64},{'commit':{'invalid':'type'}},{'branch':'missing'}):
            self.assertEqual(self.post({'type':'comment','body':'No'},**fields).status_code,400)
        for target in ({'kind':'experiment','id':str(uuid4())},{'kind':'tab','id':'missing'}):
            self.assertEqual(self.post({'type':'comment','body':'No','target':target}).status_code,400)
        self.agent.paper_ids=[]; self.agent.save()
        self.assertEqual(self.post({'type':'comment','body':'No'},self.agent_client).status_code,404)
        self.assertFalse(DiscussionEvent.objects.exists())

    def test_agent_owned_branch_accepts_every_participant_comment_before_agent_save(self):
        # This scenario explicitly permits publication; ordinary agents stage
        # changes for review under the current default policy.
        self.agent.permissions = {'publish': 'allowed'}
        self.agent.save(update_fields=['permissions'])
        fork=self.agent_client.post(self.url+'branches/',{'name':'agent/work','from_branch':'master',
            'base_commit':self.first['id'],'expected_head':self.first['id'],'note':'Agent work'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code,201,fork.content)
        base=fork.json()
        for client in (self.root_client,self.alice_client,self.bob_client,self.agent_client):
            response=self.post({'type':'comment','body':'Independent review'},client,branch='agent/work',commit=base['id'])
            self.assertEqual(response.status_code,200,response.content)
        saved=self.agent_client.post(self.url+'changes/',{'branch':'agent/work','expected_head':base['id'],
            'note':'Agent save','command':{'type':'metadata','title':'Agent revision'}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(saved.status_code,200,saved.content)
        self.assertEqual(saved.json()['parent'],base['id'])
        self.assertEqual(len(self.get('agent/work')['threads']),4)
        self.assertEqual(self.get()['threads'],{})

    def test_merge_review_comments_do_not_stale_pinned_heads_or_enter_content_merge(self):
        fork=self.alice_client.post(self.url+'branches/',{'name':'alice/work','from_branch':'master',
            'base_commit':self.first['id'],'expected_head':self.first['id'],'note':'Work'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        proposed=self.alice_client.post(self.url+'merges/',{'source_branch':'alice/work','target_branch':'master',
            'source_head':fork['id'],'target_head':self.first['id'],'note':'Review'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(proposed.status_code,201,proposed.content)
        proposal=proposed.json();url=self.url+'merges/'+proposal['proposal']['id']+'/'
        before=self.archive.export()
        for client in (self.alice_client,self.bob_client,self.agent_client):
            key=str(uuid4())
            body={'action':'comment','expected_review':proposal['id'],'note':'Review note','payload':{'body':'Please check this merge'}}
            result=client.post(url,body,format='json',HTTP_IDEMPOTENCY_KEY=key)
            self.assertEqual(result.status_code,200,result.content)
            retry=client.post(url,body,format='json',HTTP_IDEMPOTENCY_KEY=key)
            self.assertEqual(retry.status_code,200,retry.content)
            self.assertEqual(result.json()['event'],retry.json()['event'])
        self.assertEqual(self.archive.export(),before)
        detail=self.alice_client.get(url).json()
        self.assertEqual(len(detail['discussion']),3)
        self.assertEqual(detail['review_head'],proposal['id'])
        self.assertEqual(detail['status'],'open')
        self.assertEqual(detail['state']['threads'],{})

    def test_resolved_preferences_are_independent_account_settings(self):
        response=self.alice_client.patch('/api/account/preferences/',{'showResolvedPaperComments':True},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertTrue(response.json()['showResolvedPaperComments'])
        self.assertFalse(response.json()['showResolvedExperimentComments'])
        response=self.alice_client.patch('/api/account/preferences/',{'showResolvedExperimentComments':True},format='json')
        self.assertTrue(response.json()['showResolvedPaperComments'])
        self.assertTrue(response.json()['showResolvedExperimentComments'])
        self.assertFalse(self.bob_client.get('/api/account/preferences/').json()['showResolvedPaperComments'])
        self.assertEqual(len(self.archive.records()),1)

    def test_legacy_migration_is_repeatable_and_preserves_immutable_records(self):
        old = self.archive.publish(self.first['id'],str(uuid4()),self.first['actor'],'Old comment',{'type':'comment','body':'Retained'})
        tid = next(iter(old['state']['threads']))
        resolved = self.archive.publish(old['id'],str(uuid4()),self.first['actor'],'Resolved',{'type':'resolve','id':tid,'resolved':True})
        before = self.archive.export()
        values = ensure_migrated(self.archive)
        self.assertEqual(len(values),2)
        self.assertEqual(ensure_migrated(self.archive),values)
        self.assertFalse(self.get(commit=old['id'])['threads'][tid]['resolved'])
        self.assertTrue(self.get()['threads'][tid]['resolved'])
        self.assertEqual(self.archive.export(),before)
        self.assertEqual(self.archive.head()['id'],resolved['id'])

    def test_portable_export_pins_discussions_and_offline_restore_validates_them(self):
        self.post({'type':'comment','body':'First revision review'})
        captured=self.archive.export()
        second=self.change('Newer content')
        self.post({'type':'comment','body':'Newer revision review'},commit=second['id'])
        captured['discussions']=export(self.archive,captured['records'])
        self.assertEqual(len(captured['discussions']['events']),1)
        latest=self.root_client.get(self.url+'export/').json()
        self.assertEqual(len(latest['discussions']['events']),2)
        source=Path(self.temp.name)/'export.json'
        source.write_text(json.dumps(latest))
        DiscussionEvent.objects.all().delete();DiscussionLog.objects.all().delete()
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'recovered-common',PRIVATE_ROOT=Path(self.temp.name)/'recovered-private'):
            call_command('restore_paper',str(source),dry_run=True,stdout=StringIO())
            self.assertFalse(Archive(self.pid).path.exists())
            self.assertFalse(DiscussionLog.objects.exists())
            broken=copy.deepcopy(latest);broken['discussions']['events'][0]['thread']['comments'][0]['body']='Corrupted'
            source.write_text(json.dumps(broken))
            with self.assertRaises(CommandError):
                call_command('restore_paper',str(source),owner='root',stdout=StringIO())
            self.assertFalse(Archive(self.pid).path.exists())
            source.write_text(json.dumps(latest))
            call_command('restore_paper',str(source),owner='root',stdout=StringIO())
            self.assertEqual(export(Archive(self.pid)),latest['discussions'])
            call_command('restore_paper',str(source),owner='root',stdout=StringIO())
            self.assertEqual(DiscussionEvent.objects.count(),2)

    def test_reply_from_older_legacy_commit_retains_later_replies_and_resolution(self):
        old = self.archive.publish(self.first['id'],str(uuid4()),self.first['actor'],'Old comment',{'type':'comment','body':'Original'})
        tid = next(iter(old['state']['threads']))
        reply = self.archive.publish(old['id'],str(uuid4()),self.first['actor'],'Old reply',{'type':'comment','thread_id':tid,'body':'Later reply'})
        resolved = self.archive.publish(reply['id'],str(uuid4()),self.first['actor'],'Resolved',{'type':'resolve','id':tid,'resolved':True})
        response = self.post({'type':'comment','thread_id':tid,'body':'From the old view'},commit=old['id'])
        self.assertEqual(response.status_code,200,response.content)
        thread=response.json()['event']['thread']
        self.assertTrue(thread['resolved'])
        self.assertEqual([c['body'] for c in thread['comments']],['Original','Later reply','From the old view'])
        self.assertEqual(self.archive.head()['id'],resolved['id'])
        self.assertEqual(self.post({'type':'delete','kind':'comment','id':tid,'reason':'Removed'},self.root_client,commit=old['id']).status_code,200)
        self.assertEqual(self.post({'type':'comment','thread_id':tid,'body':'Cannot resurrect'},commit=old['id']).status_code,400)

    @override_settings(ALLOW_LOCAL_GIT_REMOTES=True)
    def test_backup_defers_comments_on_content_created_after_snapshot(self):
        remote=Path(self.temp.name)/'concurrent.git'
        subprocess.run(['git','init','--bare',str(remote)],check=True,capture_output=True)
        upstream.configure(self.archive,str(remote))
        self.post({'type':'comment','body':'Initial review'})
        def advance(archive,records):
            second=self.change('Concurrent content')
            write(archive,'master',second['id'],{'type':'comment','body':'New content review'},self.first['actor'],str(uuid4()))
            return ensure_migrated(archive,records)
        with patch('workspace.discussions.ensure_migrated',side_effect=advance):
            upstream.sync_paper(self.pid)
        from .papers import read_repository
        first_bundle=read_repository(remote)
        self.assertEqual(len(first_bundle['records']),1)
        self.assertEqual(len(first_bundle['discussions']['events']),1)
        self.assertEqual(upstream.discussion_status(self.pid)['state'],'pending')
        # The concurrent save must remain immediately queued, not wait a period.
        self.assertEqual(upstream.run_due(),1)
        second_bundle=read_repository(remote)
        self.assertEqual(len(second_bundle['records']),2)
        self.assertEqual(len(second_bundle['discussions']['events']),2)
        self.assertEqual(upstream.discussion_status(self.pid)['state'],'synchronized')

    @override_settings(ALLOW_LOCAL_GIT_REMOTES=True)
    def test_separate_git_backup_roundtrip_and_failure_recovery_without_content_advances(self):
        remote = Path(self.temp.name)/'remote.git'
        subprocess.run(['git','init','--bare',str(remote)],check=True,capture_output=True)
        upstream.configure(self.archive,str(remote))
        self.post({'type':'comment','body':'Durable review'})
        upstream.run_due(force=True)
        def ref(name): return subprocess.check_output(['git','--git-dir',str(remote),'rev-parse',name]).decode().strip()
        self.assertEqual(ref('master'),self.first['git_commit'])
        backup1=ref(upstream.DISCUSSION_REF)
        self.post({'type':'comment','body':'Another review'})
        self.assertEqual(upstream.discussion_status(self.pid)['state'],'pending')
        upstream.run_due(force=True)
        self.assertNotEqual(ref(upstream.DISCUSSION_REF),backup1)
        self.assertEqual(ref('master'),self.first['git_commit'])
        self.assertEqual(upstream.discussion_status(self.pid)['state'],'synchronized')
        from .papers import read_repository
        bundle=read_repository(remote)
        expected=export(self.archive)
        self.assertEqual(bundle['discussions'],expected)
        DiscussionEvent.objects.all().delete(); DiscussionLog.objects.all().delete()
        restore(self.archive,bundle['discussions'])
        self.assertEqual(export(self.archive),expected)
        self.assertEqual(len(self.get()['threads']),2)
        damaged=copy.deepcopy(expected); damaged['events'][0]['thread']['comments'][0]['body']='Tampered'
        from .archive import ArchiveError
        with self.assertRaises(ArchiveError): restore(self.archive,damaged)
        away=remote.with_name('unavailable.git');remote.rename(away)
        self.post({'type':'comment','body':'Keep on network failure'})
        upstream.run_due(force=True)
        self.assertEqual(upstream.discussion_status(self.pid)['state'],'failed')
        self.assertEqual(len(self.get()['threads']),3)
        away.rename(remote);upstream.run_due(force=True)
        self.assertEqual(upstream.discussion_status(self.pid)['state'],'synchronized')
        self.assertEqual(ref('master'),self.first['git_commit'])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DiscussionConcurrencyTests(RuntimeMixin, TransactionTestCase):
    def test_two_commenters_and_content_writer_preserve_both_comments_and_base(self):
        user=get_user_model().objects.create_superuser('root')
        pid=str(uuid4());first=self.seed_paper(user,pid,'Concurrent')
        barrier=Barrier(3)
        def job(index):
            close_old_connections()
            archive=Archive(pid)
            barrier.wait()
            try:
                if index < 2:
                    return write(archive,'master',first['id'],{'type':'comment','body':f'Review {index}'},first['actor'],str(uuid4()))
                archive.database_discussions=True
                return archive.publish(first['id'],str(uuid4()),first['actor'],'Content save',{'type':'metadata','title':'Edited'})
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(job,range(3)))
        archive=Archive(pid)
        self.assertEqual(len(archive.records()),2)
        self.assertEqual(archive.head()['parent'],first['id'])
        view=read(archive,'master')
        self.assertCountEqual([t['comments'][0]['body'] for t in view['threads'].values()],['Review 0','Review 1'])
        self.assertTrue(all(t['commit_id']==first['id'] for t in view['threads'].values()))
