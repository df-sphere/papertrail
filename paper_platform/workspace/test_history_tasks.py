"""Retained commit tasks are distinct from database reminders and discussion requests."""
from uuid import uuid4

from .models import Membership
from .test_staging import StagingTestBase


class HistoryTaskTests(StagingTestBase):
    def change(self, command, client=None, branch='master', key=None, head=None, status=200):
        result=(client or self.client).post(f'/api/papers/{self.pid}/changes/',
            {'branch':branch,'expected_head':head or self.archive.head(branch)['id'],
             'note':'Synthetic task lifecycle','command':command},format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(result.status_code,status,result.content)
        return result.json()

    def snapshot(self,commit,branch='master'):
        result=self.other.get(f'/api/papers/{self.pid}/?branch={branch}&commit={commit}')
        self.assertEqual(result.status_code,200,result.content)
        return result.json()['state']['tasks']

    def pending(self,client=None):
        result=(client or self.other).get(f'/api/papers/{self.pid}/pending/')
        self.assertEqual(result.status_code,200,result.content)
        return result.json()

    def discussion(self,commit,command):
        result=self.other.post(f'/api/papers/{self.pid}/discussions/',
            {'branch':'master','commit_id':commit,'command':command},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code,200,result.content)
        return result.json()['event']['thread']

    def test_tasks_follow_exact_commit_and_branch_without_changing_old_snapshots(self):
        created=self.change({'type':'task','title':'Check precision','owner':'alice','status':'open'})
        identity=next(iter(created['state']['tasks']))
        fork=self.other.post(f'/api/papers/{self.pid}/branches/',
            {'name':'alice/tasks','from_branch':'master','base_commit':created['id'],
             'expected_head':created['id'],'note':'Task branch'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code,201,fork.content)
        done=self.change({'type':'task','id':identity,'title':'Check precision','owner':'alice','status':'done'})
        working=self.change({'type':'task','id':identity,'title':'Independent task title','owner':'bob','status':'in_progress'},self.other,'alice/tasks')
        self.assertEqual(self.snapshot(self.first['id']),{})
        self.assertEqual(self.snapshot(created['id'])[identity]['status'],'open')
        self.assertEqual(self.snapshot(done['id'])[identity]['status'],'done')
        self.assertEqual(self.snapshot(working['id'],'alice/tasks')[identity]['status'],'in_progress')
        self.assertEqual(self.snapshot(created['id'],'alice/tasks')[identity]['owner'],'alice')

    def test_task_owner_does_not_assign_pending_and_comment_resolution_does_not_complete_task(self):
        created=self.change({'type':'task','title':'Old shared task','owner':'alice'})
        identity=next(iter(created['state']['tasks']))
        self.assertEqual(self.pending()['pending_count'],0)
        self.assertEqual(self.pending(self.client)['pending_count'],0)
        before=self.archive.export()
        thread=self.discussion(created['id'],{'type':'comment','body':'Please review this task',
            'target':{'kind':'task','id':identity},'recipient':{'kind':'user','id':f'human:{self.alice.pk}'}})
        pending=self.pending();self.assertEqual(pending['counts']['comment'],1)
        self.assertEqual(pending['items'][0]['target'],{'kind':'task','id':identity})
        self.discussion(created['id'],{'type':'resolve','id':thread['id'],'resolved':True})
        self.assertEqual(self.pending()['pending_count'],0)
        self.assertEqual(self.archive.head()['state']['tasks'][identity]['status'],'open')
        self.assertEqual(self.archive.export(),before)
        reminder=self.other.post(f'/api/papers/{self.pid}/reminders/',{'title':'New personal reminder'},
            format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(reminder.status_code,201,reminder.content)
        self.assertEqual(self.pending()['counts']['reminder'],1)
        self.assertNotIn('New personal reminder',str(self.snapshot(created['id'])))

    def test_reviewers_cannot_change_task_content_but_can_discuss_retained_task(self):
        made=self.change({'type':'task','title':'Reviewer task'})
        identity=next(iter(made['state']['tasks']))
        Membership.objects.filter(user=self.alice,paper_id=self.pid).update(role='reviewer')
        self.change({'type':'task','id':identity,'title':'Not allowed','status':'done'},self.other,status=403)
        self.discussion(made['id'],{'type':'comment','body':'Reviewer may discuss',
            'target':{'kind':'task','id':identity}})
        invalid=self.other.post(f'/api/papers/{self.pid}/discussions/',
            {'branch':'master','commit_id':self.first['id'],'command':{'type':'comment','body':'Too early',
             'target':{'kind':'task','id':identity}}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(invalid.status_code,400,invalid.content)

    def test_task_retries_are_idempotent_and_invalid_status_does_not_advance_head(self):
        key=str(uuid4());command={'type':'task','title':'One task'}
        result=self.change(command,key=key)
        repeated=self.change(command,key=key,head=self.first['id'])
        self.assertEqual(result['id'],repeated['id'])
        identity=next(iter(result['state']['tasks']));before=self.archive.export()
        self.change({'type':'task','id':identity,'title':'One task','status':'resolved'},status=400)
        self.assertEqual(self.archive.export(),before)
        self.assertEqual(len(self.archive.head()['state']['tasks']),1)
