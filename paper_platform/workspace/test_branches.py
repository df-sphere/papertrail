import copy
import io
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from django.test import SimpleTestCase, TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from .archive import Archive, ArchiveError, Conflict, initial_state, immutable_write, fingerprint, canonical, branch_heads, parents_of
from .merging import MergeReview, merge_states
from .tests import RuntimeMixin
from .models import Membership
from .auth import issue_agent


class BranchTests(RuntimeMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.archive=Archive(str(uuid4()))
        self.actor={'id':'human:1','kind':'human','label':'Alice','deletion_admin':False}
        self.root={**self.actor,'id':'human:root','label':'root','deletion_admin':True}
        self.first=self.archive.publish(None,str(uuid4()),self.actor,'Created paper',{'type':'create'},initial_state('Original title'))
        self.reviews=MergeReview(self.archive)

    def change(self,branch,command,actor=None):
        return self.archive.publish(self.archive.head(branch)['id'],str(uuid4()),actor or self.actor,'Changed '+command['type'],command,branch=branch)

    def fork(self,name,base=None,actor=None):
        return self.archive.fork(name,base or self.archive.head()['id'],'master',self.archive.head()['id'],actor or self.actor,'Start independent review',str(uuid4()))

    def propose(self,source):
        record=self.reviews.create(source,'master',self.archive.head(source)['id'],self.archive.head()['id'],self.actor,'Review proposed changes',str(uuid4()))
        return self.reviews.detail(record['proposal']['id'])

    def choose(self,p,conflict,choice,actor=None,value=None):
        self.reviews.update(p['id'],p['review_head'],'resolve',{'conflict_id':conflict['id'],'choice':choice,'value':value,'reason':'Reviewed this difference'},actor or self.actor,'Saved conflict decision',str(uuid4()))
        return self.reviews.detail(p['id'])

    def finish(self,p,**kwargs):
        return self.reviews.complete(p['id'],p['review_head'],p['source_head'],p['target_head'],kwargs.get('confirmed',True),kwargs.get('actor',self.root),'Reviewed and merged',kwargs.get('key',str(uuid4())))

    def test_fork_restores_complete_snapshot_and_preserves_later_work(self):
        later=self.change('master',{'type':'task','title':'Later task'})
        fork=self.fork('restored',self.first['id'])
        self.assertEqual(fork['state'],self.first['state'])
        self.assertEqual(fork['parent'],self.first['id'])
        self.assertEqual(self.archive.head()['id'],later['id'])
        self.change('restored',{'type':'metadata','title':'Independent title'})
        self.assertEqual(self.archive.head()['state']['title'],'Original title')
        with self.assertRaises(Conflict):self.fork('restored')
        with self.assertRaises(ArchiveError):self.fork('../unsafe')

    def test_concurrent_writers_on_different_branches_both_survive(self):
        self.fork('one');self.fork('two')
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda b:self.change(b,{'type':'comment','body':b}),['one','two']))
        self.assertEqual(len(results),2)
        for branch in ('one','two'):
            self.assertEqual(next(iter(self.archive.head(branch)['state']['threads'].values()))['comments'][0]['body'],branch)
        self.assertEqual(self.archive.head()['id'],self.first['id'])

    def test_merge_keeps_independent_replies_and_all_parent_histories(self):
        r=self.change('master',{'type':'comment','body':'Initial question'})
        thread=next(iter(r['state']['threads']))
        self.fork('reviewer')
        self.change('master',{'type':'comment','thread_id':thread,'body':'Human reply'})
        self.change('reviewer',{'type':'comment','thread_id':thread,'body':'Agent reply'})
        proposal=self.propose('reviewer')
        self.assertEqual(proposal['unresolved'],0)
        merge=self.finish(proposal)
        self.assertEqual(len(merge['parents']),3)
        self.assertCountEqual([c['body'] for c in merge['state']['threads'][thread]['comments']],['Initial question','Human reply','Agent reply'])
        self.assertEqual(self.reviews.detail(proposal['id'])['status'],'merged')
        self.assertEqual(self.archive.head('reviewer')['id'],proposal['source_head'])
        shutil.rmtree(self.archive.private/f'{self.archive.paper_id}.git')
        self.archive.rebuild_git()
        self.assertEqual(self.archive.head()['git_commit'],merge['git_commit'])

    def test_conflicting_title_requires_saved_decision_and_human_confirmation(self):
        self.fork('draft')
        self.change('master',{'type':'metadata','title':'Target title'})
        self.change('draft',{'type':'metadata','title':'Source title'})
        p=self.propose('draft');self.assertEqual(p['unresolved'],1)
        with self.assertRaises(Conflict):self.finish(p)
        p=self.choose(p,p['conflicts'][0],'custom',value='Reviewed combined title')
        self.assertEqual(p['state']['title'],'Reviewed combined title')
        with self.assertRaises(ArchiveError):self.finish(p,confirmed=False)
        with self.assertRaises(ArchiveError):self.finish(p,actor={**self.actor,'kind':'agent'})
        key=str(uuid4());r=self.finish(p,key=key)
        self.assertEqual(r['state']['title'],'Reviewed combined title')
        self.assertEqual(self.finish(p,key=key)['id'],r['id'])

    def test_source_or_target_advance_invalidates_review_and_refresh_clears_choices(self):
        self.fork('draft')
        self.change('master',{'type':'metadata','title':'Target'})
        self.change('draft',{'type':'metadata','title':'Source'})
        p=self.propose('draft');p=self.choose(p,p['conflicts'][0],'source')
        for branch in ('master','draft'):
            self.change(branch,{'type':'task','title':'New work on '+branch})
            self.assertEqual(self.reviews.detail(p['id'])['status'],'stale')
            with self.assertRaises(Conflict):self.finish(p)
            r=self.reviews.update(p['id'],p['review_head'],'refresh',{},self.actor,'Recomputed after new work',str(uuid4()))
            p=self.reviews.detail(p['id'])
            self.assertEqual(p['resolutions'],{})
            self.assertGreater(p['unresolved'],0)
            p=self.choose(p,p['conflicts'][0],'source')
        self.assertEqual(len(self.finish(p)['state']['tasks']),2)

    def test_two_proposals_rebase_against_new_master_before_second_merge(self):
        self.fork('a');self.fork('b')
        self.change('a',{'type':'task','title':'A task'})
        self.change('b',{'type':'task','title':'B task'})
        pa,pb=self.propose('a'),self.propose('b')
        self.finish(pa)
        with self.assertRaises(Conflict):self.finish(pb)
        self.reviews.update(pb['id'],pb['review_head'],'refresh',{},self.actor,'Review updated master',str(uuid4()))
        pb=self.reviews.detail(pb['id']);merged=self.finish(pb)
        self.assertCountEqual([t['title'] for t in merged['state']['tasks'].values()],['A task','B task'])

    def test_deletion_and_resurrection_always_require_root_even_without_other_changes(self):
        r=self.change('master',{'type':'experiment','title':'Evidence','question':'Keep original record'})
        ex=next(iter(r['state']['experiments']));self.fork('deleted',actor=self.root)
        self.change('deleted',{'type':'delete','kind':'experiment','id':ex,'reason':'Mistake'},self.root)
        p=self.propose('deleted');self.assertEqual(p['unresolved'],1)
        self.assertTrue(p['conflicts'][0]['root_required'])
        with self.assertRaises(ArchiveError):self.choose(p,p['conflicts'][0],'source')
        with self.assertRaises(ArchiveError):self.choose(p,p['conflicts'][0],'source',actor={**self.root,'kind':'agent'})
        p=self.choose(p,p['conflicts'][0],'source',actor=self.root)
        self.assertIn('deleted',self.finish(p)['state']['experiments'][ex])
        self.fork('restore-evidence',r['id'])
        p=self.propose('restore-evidence')
        self.assertTrue(p['conflicts'][0]['root_required'])
        p=self.choose(p,p['conflicts'][0],'source',actor=self.root)
        self.assertNotIn('deleted',self.finish(p)['state']['experiments'][ex])

    def test_resolving_discussion_concurrent_with_new_reply_requires_review(self):
        r=self.change('master',{'type':'comment','body':'Question'})
        thread=next(iter(r['state']['threads']));self.fork('reply')
        self.change('master',{'type':'resolve','id':thread,'resolved':True})
        self.change('reply',{'type':'comment','thread_id':thread,'body':'New unresolved question'})
        p=self.propose('reply')
        c=next(c for c in p['conflicts'] if c['kind']=='discussion-status')
        p=self.choose(p,c,'source')
        merged=self.finish(p)
        self.assertFalse(merged['state']['threads'][thread]['resolved'])
        self.assertEqual(len(merged['state']['threads'][thread]['comments']),2)

    def test_manuscripts_and_measurements_are_atomic_conflicts(self):
        base=initial_state('Paper')
        target=copy.deepcopy(base);source=copy.deepcopy(base)
        target['manuscript']={'sha256':'a','name':'A','size':1}
        source['manuscript']={'sha256':'b','name':'B','size':1}
        _,conflicts=merge_states(base,target,source)
        self.assertEqual([c['kind'] for c in conflicts],['manuscript'])
        base['experiments']={'e':{'metrics':[{'value':1}]}}
        target=copy.deepcopy(base);source=copy.deepcopy(base)
        target['experiments']['e']['metrics'][0]['value']=2
        source['experiments']['e']['metrics'][0]['value']=3
        _,conflicts=merge_states(base,target,source)
        self.assertEqual([c['kind'] for c in conflicts],['measurements'])

    def test_proposal_retry_failure_and_stale_review_do_not_move_target(self):
        self.fork('draft');self.change('draft',{'type':'metadata','title':'Draft title'})
        args=('draft','master',self.archive.head('draft')['id'],self.archive.head()['id'],self.actor,'Review',str(uuid4()))
        a=self.reviews.create(*args);b=self.reviews.create(*args)
        self.assertEqual(a['id'],b['id'])
        p=self.reviews.detail(a['proposal']['id'])
        update=self.reviews.update(p['id'],p['review_head'],'comment',{'body':'Please review'},self.actor,'Review comment',str(uuid4()))
        with self.assertRaises(Conflict):self.finish(p)
        p=self.reviews.detail(p['id']);target=self.archive.head()['id']
        with patch('workspace.archive.os.link',side_effect=OSError('Injected failure')):
            with self.assertRaises(OSError):self.finish(p)
        self.assertEqual(self.archive.head()['id'],target)

    def test_single_author_update_merges_without_inventing_an_identity(self):
        base=initial_state('Paper')
        base['tasks']['task']={'title':'Original task','actor':self.actor}
        target=copy.deepcopy(base);source=copy.deepcopy(base)
        target['tasks']['task']['title']='Updated title'
        source['tasks']['task']['actor']=self.root
        merged,conflicts=merge_states(base,target,source)
        self.assertEqual(conflicts,[])
        self.assertEqual(merged['tasks']['task']['actor'],self.root)
        self.assertEqual(merged['tasks']['task']['title'],'Updated title')
        target['tasks']['task']['actor']={**self.actor,'label':'Updated display name'}
        _,conflicts=merge_states(base,target,source)
        self.assertEqual([c['kind'] for c in conflicts],['attribution'])

    def test_deleted_thread_keeps_replies_and_merge_reviews_survive_restore(self):
        r=self.change('master',{'type':'comment','body':'Original question'})
        thread=next(iter(r['state']['threads']));self.fork('discussion-review')
        self.change('master',{'type':'comment','thread_id':thread,'body':'Reply retained on target'})
        self.change('discussion-review',{'type':'delete','kind':'comment','id':thread,'reason':'Duplicate thread'},self.root)
        p=self.propose('discussion-review')
        p=self.choose(p,p['conflicts'][0],'source',actor=self.root)
        merged=self.finish(p)
        self.assertIn('deleted',merged['state']['threads'][thread])
        self.assertEqual(len(merged['state']['threads'][thread]['comments']),2)
        export=self.archive.export()
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored',PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            self.assertEqual(Archive.restore_bundle(export)['id'],merged['id'])
            restored=Archive(self.archive.paper_id)
            review=MergeReview(restored).detail(p['id'])
            self.assertEqual(review['status'],'merged')
            self.assertEqual(review['resolutions'],p['resolutions'])
            self.assertEqual(restored.head()['parents'],merged['parents'])

    def test_legacy_record_bytes_and_git_ids_survive_new_branch_history(self):
        archive=Archive(str(uuid4()));state=initial_state('Legacy')
        when='2026-11-18T12:00:00+00:00'
        old={'schema':1,'paper_id':archive.paper_id,'branch':'master','sequence':1,'parent':None,'git_commit':archive.git_commit(state,self.actor,when,'Legacy create',None),'created_at':when,'actor':self.actor,'note':'Legacy create','request_id':str(uuid4()),'request_hash':fingerprint(canonical({'actor':self.actor['id'],'command':{'type':'create'},'note':'Legacy create'})),'state':state}
        old['id']=fingerprint(canonical(old));path=archive.path/'commits'/f'000000000001-{old["id"]}.json'
        immutable_write(path,canonical(old));original=path.read_bytes()
        archive.fork('new',old['id'],'master',old['id'],self.actor,'Fork old snapshot',str(uuid4()))
        archive.rebuild_git()
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(archive.head()['git_commit'],old['git_commit'])
        export=archive.export()
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored',PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            self.assertEqual(Archive.restore_bundle(export)['id'],old['id'])
            self.assertEqual(set(branch_heads(Archive(archive.paper_id).records())),{'master','new'})


# Reuse setup only, without rerunning the inherited Stage 1 test methods.
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BranchAPITests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        User=get_user_model()
        self.alice=User.objects.create_user(username='alice',password='test-password-823',first_name='Alice')
        self.bob=User.objects.create_user(username='bob',password='test-password-823',first_name='Bob')
        self.root=User.objects.create_user(username='root',password='test-password-823',is_superuser=True)
        self.client=APIClient();self.client.force_login(self.alice)
        self.pid=str(uuid4())
        response=self.client.post('/api/papers/',{'id':self.pid,'title':'A generic paper'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,201,response.content)
        self.initial=response.json()
        Membership.objects.create(paper_id=self.pid,user=self.bob,role='reviewer')
        Membership.objects.create(paper_id=self.pid,user=self.root,role='owner')
        _,token=issue_agent(self.alice,'ResearchAgent',[self.pid])
        self.agent_client=APIClient();self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)

    def test_shared_branch_api_and_owner_only_completion(self):
        r=self.agent_client.post(f'/api/papers/{self.pid}/branches/',{'name':'agent-work','base_commit':self.initial['id'],'expected_head':self.initial['id'],'note':'Agent branch'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(r.status_code,201,r.content)
        branch=r.json()
        r=self.agent_client.post(f'/api/papers/{self.pid}/changes/',{'branch':'agent-work','expected_head':branch['id'],'note':'Agent title','command':{'type':'metadata','title':'Agent title'}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(r.status_code,200,r.content)
        source=r.json()
        self.assertEqual(self.client.get(f'/api/papers/{self.pid}/').json()['state']['title'],'A generic paper')
        self.assertEqual(self.client.get(f'/api/papers/{self.pid}/?branch=agent-work').json()['state']['title'],'Agent title')
        self.assertEqual(self.client.get(f'/api/papers/{self.pid}/?commit={source["id"]}').status_code,404)
        r=self.agent_client.post(f'/api/papers/{self.pid}/merges/',{'source_branch':'agent-work','target_branch':'master','source_head':source['id'],'target_head':self.initial['id'],'note':'Please review'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(r.status_code,201,r.content)
        proposal=r.json();url=f'/api/papers/{self.pid}/merges/{proposal["proposal"]["id"]}/'
        payload={'action':'complete','expected_review':proposal['id'],'expected_source':source['id'],'expected_target':self.initial['id'],'confirm_review':True,'note':'Owner reviewed'}
        self.assertEqual(self.agent_client.post(url,payload,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code,403)
        reviewer=APIClient();reviewer.force_login(self.bob)
        self.assertEqual(reviewer.post(url,payload,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code,403)
        self.assertEqual(self.client.post(url,payload,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code,403)
        root_client=APIClient();root_client.force_login(self.root)
        result=root_client.post(url,payload,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code,200,result.content)
        self.assertEqual(len(result.json()['parents']),3)
        self.assertEqual(self.client.get(url).json()['status'],'merged')

    def test_review_branch_cannot_be_edited_through_regular_api(self):
        response=self.client.post(f'/api/papers/{self.pid}/branches/',{'name':'review/forged','base_commit':self.initial['id'],'expected_head':self.initial['id'],'note':'Invalid'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,400)
