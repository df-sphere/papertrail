import copy
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from .archive import Archive, ArchiveError
from .auth import attribution, issue_agent, AttributedActor
from .conflicts import PendingConflict, plan
from .models import ContentConflict, Membership, PaperUpstream
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ConflictTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        users=get_user_model()
        self.root=users.objects.create_superuser('root')
        self.alice=users.objects.create_user('alice')
        self.bob=users.objects.create_user('bob')
        self.pid=str(uuid4());self.first=self.seed_paper(self.root,self.pid,'Original')
        for user in (self.alice,self.bob): Membership.objects.create(paper_id=self.pid,user=user,role='editor')
        self.root_client=APIClient();self.root_client.force_login(self.root)
        self.alice_client=APIClient();self.alice_client.force_login(self.alice)
        self.bob_client=APIClient();self.bob_client.force_login(self.bob)
        self.agent,token=issue_agent(self.alice,'AliceWriter',[self.pid])
        self.agent_client=APIClient();self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.root_agent,token=issue_agent(self.root,'RootWriter',[self.pid])
        self.root_agent_client=APIClient();self.root_agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.archive=Archive(self.pid);self.url=f'/api/papers/{self.pid}/'

    def change(self,client,command,expected,branch='master',key=None):
        return client.post(self.url+'changes/',{'branch':branch,'expected_head':expected,'note':'Reviewable save','command':command},
                           format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def fork(self,client,name):
        result=client.post(self.url+'branches/',{'name':name,'from_branch':'master','base_commit':self.first['id'],
            'expected_head':self.archive.head()['id'],'note':'Shared work'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code,201,result.content);return result.json()

    def details(self,identity,client=None):
        result=(client or self.root_client).get(self.url+f'conflicts/{identity}/')
        self.assertEqual(result.status_code,200,result.content);return result.json()

    def action(self,detail,action,client=None,key=None,**extra):
        return (client or self.root_client).post(self.url+f'conflicts/{detail["id"]}/',
            {'action':action,'expected_revision':detail['revision'],**extra},format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def collision(self):
        latest=self.change(self.root_client,{'type':'metadata','title':'Human title','description':'Human description'},self.first['id']).json()
        command={'type':'metadata','title':'Agent title','description':'Agent description'}
        key=str(uuid4())
        pending=self.change(self.root_agent_client,command,self.first['id'],key=key)
        self.assertEqual(pending.status_code,409,pending.content)
        self.assertIn('conflict_review',pending.json())
        self.assertEqual(self.change(self.root_agent_client,command,self.first['id'],key=key).json(),pending.json())
        self.assertEqual(ContentConflict.objects.count(),1)
        self.assertEqual(self.archive.head()['id'],latest['id'])
        return self.details(pending.json()['conflict_review'])

    def resolve_all(self,detail,choice='incoming'):
        for item in detail['conflicts']:
            result=self.action(detail,'resolve',conflict_id=item['id'],choice=choice)
            self.assertEqual(result.status_code,200,result.content);detail=result.json()
        return detail

    def owned_collision(self, pid, branch):
        url = f'/api/papers/{pid}/'
        first = Archive(pid).head()
        fork = self.alice_client.post(url+'branches/', {'name': branch, 'from_branch': 'master',
            'base_commit': first['id'], 'expected_head': first['id'], 'note': 'Owned work'},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code, 201, fork.content)
        body = {'branch': branch, 'expected_head': fork.json()['id'], 'note': 'Human change',
                'command': {'type': 'metadata', 'title': 'Human title'}}
        self.assertEqual(self.alice_client.post(url+'changes/', body, format='json',
            HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code, 200)
        body.update(note='Agent submission', command={'type': 'metadata', 'title': 'Agent title'})
        response = self.agent_client.post(url+'changes/', body, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 409, response.content)
        return response.json()

    def test_global_inbox_lists_only_owned_reviews_across_papers_and_branches(self):
        root_review = self.collision()
        second = str(uuid4())
        self.seed_paper(self.root, second, 'Another paper')
        Membership.objects.create(user=self.alice, paper_id=second, role='editor')
        self.agent.paper_ids.append(second); self.agent.save()
        incoming = [self.owned_collision(pid, branch) for pid, branch in
                    ((self.pid, 'alice/one'), (self.pid, 'alice/two'), (second, 'alice/one'))]
        response = self.alice_client.get('/api/conflicts/')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response.json()['count'], 3)
        rows = response.json()['items']
        self.assertEqual({row['id'] for row in rows}, {row['conflict_review'] for row in incoming})
        self.assertEqual({row['paper_id'] for row in rows}, {self.pid, second})
        self.assertEqual({row['paper_title'] for row in rows}, {'Human title', 'Another paper'})
        for row in rows:
            self.assertTrue(row['can_resolve'])
            self.assertEqual(row['incoming_actor']['name'], 'AliceWriter')
            self.assertNotIn('state', row)
            self.assertNotIn('conflicts', row)
        self.assertEqual(self.bob_client.get('/api/conflicts/').json(), {'count': 0, 'items': []})
        self.assertEqual([row['id'] for row in self.root_client.get('/api/conflicts/').json()['items']], [root_review['id']])
        for client in (self.agent_client, self.root_agent_client):
            self.assertEqual(client.get('/api/conflicts/').status_code, 403)
        self.assertEqual(APIClient().get('/api/conflicts/').status_code, 401)

    def test_review_links_are_stable_authorized_and_survive_completion(self):
        detail = self.collision()
        expected = f'/?paper={self.pid}&conflict={detail["id"]}'
        self.assertEqual(detail['review_url'], expected)
        self.assertEqual(detail['paper_id'], self.pid)
        self.assertEqual(self.root_client.get('/api/conflicts/').json()['items'][0]['review_url'], expected)
        row = ContentConflict.objects.get(pk=detail['id'])
        self.assertEqual(PendingConflict(row).review_url, expected)
        finished = self.action(self.resolve_all(detail), 'complete', confirmed=True, note='Resolve incoming')
        self.assertEqual(finished.status_code, 200, finished.content)
        self.assertEqual(self.root_client.get('/api/conflicts/').json(), {'count': 0, 'items': []})
        self.assertEqual(self.details(detail['id'])['review_url'], expected)
        self.assertEqual(self.details(detail['id'])['status'], 'resolved')

    def test_inbox_rechecks_membership_imported_branches_and_removed_papers(self):
        from django.utils import timezone
        pending = self.owned_collision(self.pid, 'alice/one')
        self.assertEqual(pending['review_url'], f'/?paper={self.pid}&conflict={pending["conflict_review"]}')
        self.assertEqual(self.alice_client.get('/api/conflicts/').json()['count'], 1)
        membership = Membership.objects.get(user=self.alice, paper_id=self.pid)
        membership.role = 'reviewer'; membership.save()
        self.assertEqual(self.alice_client.get('/api/conflicts/').json()['count'], 0)
        membership.role = 'editor'; membership.save()
        registration = PaperUpstream.objects.create(paper_id=self.pid, imported_branches=['alice/one'])
        self.assertEqual(self.alice_client.get('/api/conflicts/').json()['count'], 0)
        registration.imported_branches = []; registration.save()
        self.assertEqual(self.alice_client.get('/api/conflicts/').json()['count'], 1)
        registration.removed_at = timezone.now(); registration.save()
        self.assertEqual(self.alice_client.get('/api/conflicts/').json()['count'], 0)
        self.assertEqual(self.alice_client.get(self.url+f'conflicts/{pending["conflict_review"]}/').status_code, 404)
        registration.removed_at = None; registration.save()
        membership.delete()
        self.assertEqual(self.alice_client.get('/api/conflicts/').json()['count'], 0)
        self.assertEqual(self.alice_client.get(self.url+f'conflicts/{pending["conflict_review"]}/').status_code, 404)

    def test_discarded_review_leaves_inbox_without_changing_content(self):
        detail = self.collision()
        before = self.archive.head()['id']
        discarded = self.action(detail, 'discard')
        self.assertEqual(discarded.status_code, 200, discarded.content)
        self.assertEqual(self.root_client.get('/api/conflicts/').json()['count'], 0)
        self.assertEqual(self.archive.head()['id'], before)
        self.assertEqual(self.details(detail['id'])['status'], 'discarded')

    def test_global_list_snapshots_reviews_before_concurrent_publication(self):
        detail = self.collision()
        original_records = Archive.records
        fired = False
        def read_with_new_review(archive):
            nonlocal fired
            snapshot = original_records(archive)
            if not fired:
                fired = True
                base = self.archive.head()['id']
                self.change(self.root_client, {'type': 'metadata', 'title': 'New current'}, base)
                response = self.change(self.root_agent_client, {'type': 'metadata', 'title': 'New incoming'}, base)
                self.assertEqual(response.status_code, 409, response.content)
            return snapshot
        with patch.object(Archive, 'records', read_with_new_review):
            response = self.root_client.get('/api/conflicts/')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([row['id'] for row in response.json()['items']], [detail['id']])
        self.assertEqual(self.root_client.get('/api/conflicts/').json()['count'], 2)

    def test_user_and_owned_agents_share_branches_in_both_creation_directions(self):
        for creator,name in ((self.alice_client,'human-work'),(self.agent_client,'agent-work')):
            head=self.fork(creator,name)
            for client in (self.alice_client,self.agent_client):
                result=self.change(client,{'type':'metadata','title':str(uuid4())},head['id'],branch=name)
                self.assertEqual(result.status_code,200,result.content);head=result.json()
            self.assertEqual(self.change(self.bob_client,{'type':'metadata','title':'Forbidden'},head['id'],branch=name).status_code,403)
            self.assertEqual(self.change(self.root_client,{'type':'metadata','title':'Forbidden'},head['id'],branch=name).status_code,403)
            self.assertEqual(self.change(self.bob_client,{'type':'comment','body':'Allowed'},head['id'],branch=name).status_code,200)

    def test_root_agent_writes_master_without_acquiring_admin_or_deletion_permissions(self):
        result=self.change(self.root_agent_client,{'type':'experiment','title':'Agent result','question':'Test'},self.first['id'])
        self.assertEqual(result.status_code,200,result.content)
        record=result.json();self.assertEqual(record['actor']['kind'],'agent')
        self.assertFalse(record['actor']['deletion_admin'])
        eid=next(iter(record['state']['experiments']))
        self.assertEqual(self.change(self.root_agent_client,{'type':'delete','kind':'experiment','id':eid,'reason':'No'},record['id']).status_code,400)
        self.assertEqual(self.root_agent_client.get('/api/account/ssh-keys/').status_code,403)
        self.assertEqual(self.change(self.agent_client,{'type':'metadata','title':'No'},record['id']).status_code,403)
        self.root_agent.paper_ids=[];self.root_agent.save()
        self.assertEqual(self.change(self.root_agent_client,{'type':'metadata','title':'No'},record['id']).status_code,404)

    def test_sequential_choices_persist_and_final_commit_preserves_history_and_attribution(self):
        detail=self.collision();self.assertEqual(detail['remaining'],2)
        self.assertEqual(self.action(detail,'complete',confirmed=True,note='Too early').status_code,409)
        item=detail['conflicts'][0];key=str(uuid4())
        first=self.action(detail,'resolve',key=key,conflict_id=item['id'],choice='current')
        self.assertEqual(first.status_code,200,first.content)
        self.assertEqual(self.action(detail,'resolve',key=key,conflict_id=item['id'],choice='current').json(),first.json())
        self.assertEqual(first.json()['remaining'],1)
        self.assertEqual(self.details(detail['id'])['conflicts'],first.json()['conflicts'])
        item=next(c for c in first.json()['conflicts'] if c['resolution'] is None)
        second=self.action(first.json(),'resolve',conflict_id=item['id'],choice='custom',value='Combined title')
        self.assertEqual(second.status_code,200,second.content)
        before=self.archive.head();key=str(uuid4())
        finished=self.action(second.json(),'complete',key=key,confirmed=True,note='Resolve shared edits')
        self.assertEqual(finished.status_code,200,finished.content)
        self.assertEqual(finished.json()['status'],'resolved')
        head=self.archive.head();self.assertEqual(head['parent'],before['id'])
        self.assertEqual(head['state']['title'],'Combined title')
        self.assertEqual(head['state']['description'],'Human description')
        self.assertEqual(head['collision']['incoming_actor']['kind'],'agent')
        self.assertEqual(head['actor']['kind'],'human')
        self.assertEqual(self.action(second.json(),'complete',key=key,confirmed=True,note='Resolve shared edits').status_code,200)
        self.assertEqual(len(self.archive.records()),3)

    def test_agents_and_other_humans_cannot_choose_owner_conflicts_and_scope_is_checked(self):
        detail=self.collision()
        for client in (self.root_agent_client,self.alice_client,self.agent_client):
            self.assertFalse(self.details(detail['id'],client)['can_resolve'])
            self.assertEqual(self.action(detail,'discard',client=client).status_code,403)
        outsider=get_user_model().objects.create_user('outsider');client=APIClient();client.force_login(outsider)
        self.assertEqual(client.get(self.url+'conflicts/').status_code,404)
        self.assertEqual(client.get(self.url+f'conflicts/{detail["id"]}/').status_code,404)
        Membership.objects.filter(paper_id=self.pid,user=self.root).update(role='reviewer')
        self.assertFalse(self.details(detail['id'])['can_resolve'])
        self.assertEqual(self.action(detail,'discard').status_code,403)

    def test_refresh_rechecks_head_and_resets_choices_without_losing_original_submission(self):
        detail=self.resolve_all(self.collision())
        incoming=copy.deepcopy(ContentConflict.objects.get(pk=detail['id']).incoming_state)
        latest=self.change(self.root_agent_client,{'type':'metadata','title':'Another agent edit'},self.archive.head()['id'])
        self.assertEqual(latest.status_code,200,latest.content)
        self.assertEqual(self.action(detail,'complete',confirmed=True,note='Stale resolution').status_code,409)
        self.assertTrue(self.details(detail['id'])['stale'])
        refreshed=self.action(detail,'refresh')
        self.assertEqual(refreshed.status_code,200,refreshed.content)
        self.assertEqual(refreshed.json()['remaining'],2)
        self.assertTrue(all(c['resolution'] is None for c in refreshed.json()['conflicts']))
        self.assertEqual(ContentConflict.objects.get(pk=detail['id']).incoming_state,incoming)
        self.assertEqual(self.action(detail,'discard').status_code,409)

    def test_nonoverlapping_submissions_prepare_combined_draft_for_confirmation(self):
        self.change(self.root_client,{'type':'metadata','title':'Human title'},self.first['id'])
        pending=self.change(self.root_agent_client,{'type':'task','title':'Agent task'},self.first['id'])
        detail=self.details(pending.json()['conflict_review'])
        self.assertEqual(detail['remaining'],0)
        self.assertEqual(detail['state']['title'],'Human title')
        self.assertEqual(len(detail['state']['tasks']),1)
        self.assertEqual(self.action(detail,'complete',confirmed=True,note='Keep independent changes').status_code,200)

    def test_review_listing_survives_a_new_submission_while_reading_content(self):
        original_records=Archive.records
        fired=False
        def read_with_concurrent_writer(archive):
            nonlocal fired
            snapshot=original_records(archive)
            if not fired:
                fired=True
                self.change(self.root_client,{'type':'metadata','title':'Concurrent accepted'},self.first['id'])
                pending=self.change(self.root_agent_client,{'type':'metadata','title':'Concurrent incoming'},self.first['id'])
                self.assertEqual(pending.status_code,409,pending.content)
            return snapshot
        with patch.object(Archive,'records',read_with_concurrent_writer):
            response=self.root_client.get(self.url+'conflicts/')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(len(self.root_client.get(self.url+'conflicts/').json()),1)

    def test_invalid_final_compile_retains_review_and_does_not_publish(self):
        def edit(body, expected, client):
            return client.post(self.url+'edit/',{'branch':'master','expected_head':expected,
                'document':{'format':'latex','title':'Original','body':body},'description':'','note':'LaTeX collision'},
                format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        source=r'\documentclass{article}\begin{document}Base\end{document}'
        base=edit(source,self.first['id'],self.root_client)
        self.assertEqual(base.status_code,200,base.content)
        accepted=edit(source.replace('Base','Human'),base.json()['id'],self.root_client)
        self.assertEqual(accepted.status_code,200,accepted.content)
        pending=edit(source.replace('Base','Agent'),base.json()['id'],self.root_agent_client)
        self.assertEqual(pending.status_code,409,pending.content)
        detail=self.details(pending.json()['conflict_review'])
        self.assertEqual(detail['remaining'],1)
        response=self.action(detail,'resolve',conflict_id=detail['conflicts'][0]['id'],choice='custom',
                             value=source.replace('Base',r'\undefinedConflictCommand'))
        self.assertEqual(response.status_code,200,response.content)
        detail=response.json();before=self.archive.export()
        preview=self.root_client.post(self.url+f'conflicts/{detail["id"]}/preview/',
                                      {'expected_revision':detail['revision']},format='json')
        self.assertEqual(preview.status_code,400,preview.content)
        self.assertIn('Undefined control sequence',preview.json()['detail'])
        result=self.action(detail,'complete',confirmed=True,note='Invalid combination')
        self.assertEqual(result.status_code,400,result.content)
        self.assertIn('Undefined control sequence',result.json()['detail'])
        self.assertEqual(self.archive.export(),before)
        self.assertEqual(self.details(detail['id'])['status'],'pending')
        corrected=self.action(detail,'resolve',conflict_id=detail['conflicts'][0]['id'],choice='incoming')
        self.assertEqual(corrected.status_code,200,corrected.content)
        self.assertEqual(self.action(corrected.json(),'complete',confirmed=True,note='Corrected LaTeX').status_code,200)


    def test_manuscript_preview_resolution_and_post_commit_database_recovery(self):
        def edit(text, expected, client):
            return client.post(self.url+'edit/', {'branch':'master','expected_head':expected,
                'document':{'format':'markdown','title':'Original','body':text},'description':'', 'note':'Source edit'},
                format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        body='First\n'+''.join(f'context {i}\n' for i in range(10))+'Last\n'
        base=edit(body,self.first['id'],self.root_client)
        self.assertEqual(base.status_code,200,base.content)
        current=edit(body.replace('First','Human first').replace('Last','Human last'),base.json()['id'],self.root_client)
        self.assertEqual(current.status_code,200,current.content)
        pending=edit(body.replace('First','Agent first').replace('Last','Agent last'),base.json()['id'],self.root_agent_client)
        self.assertEqual(pending.status_code,409,pending.content)
        detail=self.details(pending.json()['conflict_review']);self.assertEqual(detail['remaining'],2)
        detail=self.resolve_all(detail)
        before=self.archive.export()
        preview=self.root_client.post(self.url+f'conflicts/{detail["id"]}/preview/', {'expected_revision':detail['revision']},format='json')
        self.assertEqual(preview.status_code,200,preview.content[:200])
        self.assertEqual(self.archive.export(),before)
        key=str(uuid4())
        with patch.object(ContentConflict,'save',side_effect=RuntimeError('Interrupted after content publication')):
            with self.assertRaises(RuntimeError): self.action(detail,'complete',key=key,confirmed=True,note='Reviewed source')
        count=len(self.archive.records())
        self.assertEqual(self.action(detail,'complete',key=key,confirmed=True,note='Different retry').status_code,409)
        recovered=self.action(detail,'complete',key=key,confirmed=True,note='Reviewed source')
        self.assertEqual(recovered.status_code,200,recovered.content)
        self.assertEqual(recovered.json()['status'],'resolved');self.assertFalse(recovered.json()['stale'])
        self.assertTrue(recovered.json()['audit'][-1]['recovered'])
        self.assertEqual(len(self.archive.records()),count)
        self.assertEqual(self.archive.head()['parent'],current.json()['id'])
        self.assertEqual(self.archive.head()['state']['manuscript']['source']['body'],body.replace('First','Agent first').replace('Last','Agent last'))

    def test_review_validation_discard_and_comments_do_not_advance_comparison(self):
        detail=self.collision();incoming=ContentConflict.objects.get(pk=detail['id']).incoming_state
        self.assertEqual(self.action(detail,'resolve',conflict_id='unknown',choice='incoming').status_code,400)
        self.assertEqual(self.action(detail,'resolve',conflict_id=detail['conflicts'][0]['id'],choice='custom',value=[]).status_code,400)
        self.assertEqual(self.details(detail['id'])['revision'],detail['revision'])
        commented=self.change(self.bob_client,{'type':'comment','body':'Please review'},self.archive.head()['id'])
        self.assertEqual(commented.status_code,200,commented.content)
        self.assertFalse(self.details(detail['id'])['stale'])
        key=str(uuid4());closed=self.action(detail,'discard',key=key)
        self.assertEqual(closed.status_code,200,closed.content)
        self.assertEqual(self.action(detail,'refresh',key=key).status_code,409)
        self.assertEqual(ContentConflict.objects.get(pk=detail['id']).incoming_state,incoming)
        self.assertEqual(self.root_client.get(self.url+'conflicts/').json(),[])
        self.assertEqual(self.root_client.get(self.url+'conflicts/?branch=review/example').status_code,200)


class ContentMergeTests(TestCase):
    def state(self,body):
        return {'threads':{},'manuscript':{'source':{'title':'Paper','format':'latex','body':body}}}

    def test_identical_pdf_bytes_with_different_build_bases_are_not_content_conflicts(self):
        base=self.state('Original');base['artifacts']={}
        current=self.state('Changed');incoming=copy.deepcopy(current)
        current['artifacts']={'same-pdf':{'sha256':'same-pdf','build':{'base_revision':'newer'}}}
        incoming['artifacts']={'same-pdf':{'sha256':'same-pdf','build':{'base_revision':'older'}}}
        merged,items=plan(base,current,incoming)
        self.assertEqual(items,[])
        self.assertEqual(merged['artifacts'],current['artifacts'])

    def test_independent_text_regions_merge_and_conflicting_regions_are_separate_choices(self):
        base='First\n'+''.join(f'context {i}\n' for i in range(10))+'Last\n'
        current=base.replace('First','Human first').replace('Last','Human last')
        incoming=base.replace('First','Agent first').replace('Last','Agent last')
        state,conflicts=plan(self.state(base),self.state(current),self.state(incoming))
        self.assertEqual(len(conflicts),2)
        choices={conflicts[0]['id']:{'choice':'current'},conflicts[1]['id']:{'choice':'incoming'}}
        merged,items=plan(self.state(base),self.state(current),self.state(incoming),choices)
        self.assertTrue(all(c['resolution'] for c in items))
        self.assertEqual(merged['manuscript']['source']['body'],base.replace('First','Human first').replace('Last','Agent last'))
        merged,items=plan(self.state(base),self.state(base.replace('First','Human first')),self.state(base.replace('Last','Agent last')))
        self.assertEqual(items,[])
        self.assertEqual(merged['manuscript']['source']['body'],base.replace('First','Human first').replace('Last','Agent last'))

    def test_chart_and_reproduction_changes_require_a_joint_evidence_choice(self):
        evidence={'subsections':[{'charts':[{'id':'chart','figure':{'sha256':'old'},'reproduction_id':'recipe'}]}],
                  'reproductions':{'recipe':{'command':'old.py'}}}
        base={'experiments':{'experiment':{'evidence':evidence}}}
        current=copy.deepcopy(base);incoming=copy.deepcopy(base)
        current['experiments']['experiment']['evidence']['subsections'][0]['charts'][0]['figure']['sha256']='new'
        incoming['experiments']['experiment']['evidence']['reproductions']['recipe']['command']='new.py'
        merged,items=plan(base,current,incoming)
        self.assertEqual(len(items),1);self.assertEqual(items[0]['kind'],'evidence')
        self.assertEqual(merged['experiments'],current['experiments'])
        merged,_=plan(base,current,incoming,{items[0]['id']:{'choice':'incoming'}})
        self.assertEqual(merged['experiments'],incoming['experiments'])

    def test_independent_chart_changes_and_removal_vs_edit_are_preserved(self):
        base={'charts':[{'id':'a','caption':'Original'},{'id':'b','caption':'Retained'}]}
        current={'charts':[{'id':'a','caption':'Human'},{'id':'b','caption':'Retained'}]}
        incoming={'charts':[{'id':'a','caption':'Original'},{'id':'b','caption':'Retained'},{'id':'c','caption':'New'}]}
        merged,items=plan(base,current,incoming)
        self.assertEqual(items,[]);self.assertEqual([c['id'] for c in merged['charts']],['a','b','c'])
        inserted=copy.deepcopy(incoming); inserted['charts']=[inserted['charts'][0],inserted['charts'][2],inserted['charts'][1]]
        merged,items=plan(base,current,inserted)
        self.assertEqual(items,[]);self.assertEqual([c['id'] for c in merged['charts']],['a','c','b'])
        merged,items=plan(base,inserted,current)
        self.assertEqual(items,[]);self.assertEqual([c['id'] for c in merged['charts']],['a','c','b'])
        incoming['charts']=incoming['charts'][1:]
        merged,items=plan(base,current,incoming)
        self.assertEqual(len(items),1)
        merged,_=plan(base,current,incoming,{items[0]['id']:{'choice':'incoming'}})
        self.assertEqual([c['id'] for c in merged['charts']],['b','c'])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SharedSaveConcurrencyTests(RuntimeMixin,TransactionTestCase):
    def test_simultaneous_owner_and_agent_saves_retain_one_commit_and_one_review(self):
        root=get_user_model().objects.create_superuser('root');pid=str(uuid4())
        first=self.seed_paper(root,pid,'Concurrent')
        actor=AttributedActor({**first['actor'],'owner_id':str(root.pk)},master_writer=True)
        agent=AttributedActor({**actor,'id':'agent:'+str(uuid4()),'kind':'agent','deletion_admin':False},master_writer=True)
        gate=Barrier(2)
        def save(person):
            close_old_connections();archive=Archive(pid);archive.database_discussions=True;gate.wait()
            try:
                return archive.publish(first['id'],str(uuid4()),person,'Concurrent save',{'type':'metadata','title':person['id']})
            except PendingConflict as error: return error.review_id
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(save,[actor,agent]))
        self.assertEqual(len(Archive(pid).records()),2)
        self.assertEqual(ContentConflict.objects.filter(paper_id=pid).count(),1)
        self.assertEqual(sum(isinstance(r,str) for r in results),1)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EvidenceConflictTests(RuntimeMixin,TestCase):
    from .test_evidence import EvidenceTests as Fixtures
    prepare_evidence=Fixtures.prepare_evidence
    png=Fixtures.png
    file=Fixtures.file
    publish=Fixtures.publish
    saved_experiment=Fixtures.saved_experiment

    def test_competing_experiment_retains_chart_script_inputs_and_publishes_combined_state(self):
        self.prepare_evidence()
        base=self.publish().json();experiment=self.saved_experiment(base)
        current=copy.deepcopy(experiment);current.update(title='Human title',conclusions='Human conclusion')
        accepted=self.publish(current,uploads=[])
        self.assertEqual(accepted.status_code,200,accepted.content)
        self.uploads=[]
        incoming=copy.deepcopy(experiment);incoming['conclusions']='Agent conclusion'
        chart=copy.deepcopy(incoming['evidence']['subsections'][0]['charts'][0])
        chart.update(id=str(uuid4()),title='New retained chart',figure=self.file('new-plot.png',self.png('green')))
        incoming['evidence']['subsections'][0]['charts'].append(chart)
        recipe=incoming['evidence']['reproductions'][self.rep_id]
        recipe['files'].append({**self.file('extra.csv',b'x,y\n1,2\n'),'role':'input'})
        _,token=issue_agent(self.alice,'EvidenceAgent',[self.pid]);agent=APIClient();agent.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        before=self.archive.export()
        result=self.publish(incoming,client=agent,expected=base['id'])
        self.assertEqual(result.status_code,409,result.content)
        self.assertEqual(self.archive.export(),before)
        url=self.url+'conflicts/'+result.json()['conflict_review']+'/'
        detail=self.client.get(url).json();self.assertEqual(detail['remaining'],1)
        self.assertEqual({a['name'] for a in detail['incoming_files']},{'new-plot.png','extra.csv'})
        for file in detail['incoming_files']:
            downloaded=self.reviewer.get(url+'artifacts/'+file['sha256']+'/')
            self.assertEqual(downloaded.status_code,200)
            self.assertIn(file['name'],downloaded['Content-Disposition'])
        self.assertFalse(agent.get(url).json()['can_resolve'])
        response=self.client.post(url,{'action':'resolve','expected_revision':detail['revision'],
            'conflict_id':detail['conflicts'][0]['id'],'choice':'incoming'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,200,response.content)
        result=self.client.post(url,{'action':'complete','expected_revision':response.json()['revision'],
            'confirmed':True,'note':'Keep human title and new evidence'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code,200,result.content)
        final=self.archive.head('draft/charts');saved=self.saved_experiment(final)
        self.assertEqual(final['parent'],accepted.json()['id'])
        self.assertEqual(saved['title'],'Human title');self.assertEqual(saved['conclusions'],'Agent conclusion')
        self.assertEqual(len(saved['evidence']['subsections'][0]['charts']),2)
        for artifact in final['state']['artifacts'].values():
            self.assertEqual(len(self.archive.artifact(artifact['sha256'])),artifact['size'])
