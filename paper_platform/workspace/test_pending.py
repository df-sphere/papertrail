from uuid import uuid4

from rest_framework.test import APIClient

from .auth import issue_agent
from .models import CollaborationEvent, Reminder, GeneralRoom, RoomThread, Membership, StagingProposal
from .test_staging import StagingTestBase
from .tests import RuntimeMixin
from django.test import TransactionTestCase, override_settings
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


class PersonalPendingTests(StagingTestBase):
    def setUp(self):
        super().setUp()
        self.base = f'/api/papers/{self.pid}/'
        self.bob_client = APIClient(); self.bob_client.force_login(self.bob)
        self.writer, token = issue_agent(self.alice, 'Alice writer', [self.pid])
        self.writer_client = APIClient(); self.writer_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)

    def post(self, path, body, client=None, key=None, status=201):
        response = (client or self.other).post(self.base+path, body, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    def inbox(self, client=None, query=''):
        response = (client or self.other).get(self.base+'pending/'+query)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_personal_reminders_are_private_and_leave_content_heads_unchanged(self):
        before = self.archive.export()
        row = self.post('reminders/', {'title':'Check error bars','notes':'Compare both fits'})
        mine = self.inbox(); self.assertEqual(mine['counts']['reminder'], 1)
        self.assertTrue(mine['items'][0]['can_edit'])
        self.assertEqual(self.inbox(self.bob_client)['counts']['reminder'], 0)
        self.assertEqual(self.bob_client.get(self.base+f'pending/?user_id={self.alice.pk}').status_code,403)
        viewed = self.inbox(self.client, f'?user_id={self.alice.pk}')
        self.assertFalse(viewed['items'][0]['can_edit'])
        self.post('reminders/'+row['id']+'/', {'status':'done','expected_revision':1}, self.client, status=404)
        self.post('reminders/', {'title':'Spoof','owner_id':str(self.bob.pk)}, status=400)
        self.assertEqual(self.archive.export(), before)

    def test_reminder_retry_and_stale_updates_preserve_latest_text(self):
        key = str(uuid4()); body={'title':'Inspect data'}
        row=self.post('reminders/',body,key=key)
        self.assertEqual(self.post('reminders/',body,key=key),row)
        self.post('reminders/',{'title':'Different'},key=key,status=409)
        path='reminders/'+row['id']+'/'
        self.post(path,{'notes':'Latest','expected_revision':1},status=200)
        self.post(path,{'notes':'Lost update','expected_revision':1},status=409)
        self.post(path,{'status':'done','expected_revision':2},status=200)
        self.assertEqual(self.inbox()['counts']['reminder'],0)
        done=self.inbox(query='?include_done=1')['items'][0]
        self.assertEqual(done['notes'],'Latest'); self.assertEqual(done['status'],'done')
        self.assertEqual(Reminder.objects.count(),1)
        self.assertEqual(CollaborationEvent.objects.count(),3)

    def test_rooms_are_shared_in_paper_and_agent_addresses_reach_owner(self):
        before=self.archive.export()
        room=self.post('rooms/',{'title':'Methods'},self.bob_client)
        path='rooms/'+room['id']+'/threads/'
        row=self.post(path,{'body':'Check the fit','recipient':{'kind':'agent','id':f'agent:{self.writer.pk}'}},self.client)
        self.assertEqual(self.inbox()['counts']['comment'],1)
        self.assertEqual(self.inbox(self.bob_client)['counts']['comment'],0)
        self.assertEqual(self.inbox()['items'][0]['room_id'],room['id'])
        self.assertEqual(self.writer_client.get(self.base+path).json()['items'][0]['id'],row['id'])
        row=self.post(path+row['id']+'/',{'action':'reply','body':'Working on it'},self.writer_client,status=200)
        self.assertEqual(row['comments'][-1]['actor']['owner_username'],'alice')
        self.assertEqual(row['comments'][-1]['actor']['kind'],'agent')
        self.assertEqual(row['comments'][-1]['recipient']['kind'],'general')
        self.post(path+row['id']+'/',{'action':'resolve','resolved':True,'expected_revision':1},status=409)
        self.post(path+row['id']+'/',{'action':'resolve','resolved':True,'expected_revision':2},self.bob_client,status=200)
        self.assertEqual(self.inbox()['counts']['comment'],0)
        self.assertEqual(self.inbox(self.bob_client)['counts']['general_comment'],0)
        self.post(path+row['id']+'/',{'action':'resolve','resolved':False,'expected_revision':3},status=200)
        self.assertEqual(self.inbox()['counts']['comment'],1)
        self.assertEqual(self.archive.export(),before)

    def test_paper_isolation_membership_and_delegation(self):
        other_pid=str(uuid4()); self.seed_paper(self.root,other_pid,'Other paper')
        room=self.post('rooms/',{'title':'Local room'})
        self.assertEqual(self.client.get(f'/api/papers/{other_pid}/rooms/{room["id"]}/threads/').status_code,404)
        self.assertEqual(self.other.get(f'/api/papers/{other_pid}/rooms/').status_code,404)
        self.assertEqual(self.client.get(f'/api/papers/{other_pid}/rooms/').json()['items'],[])
        self.assertIn(APIClient().get(self.base+'pending/').status_code,(401,403))
        self.writer.permissions={'comments':'disabled','reminders':'disabled'};self.writer.save()
        self.post('rooms/',{'title':'Denied'},self.writer_client,status=403)
        self.post('reminders/',{'title':'Denied'},self.writer_client,status=403)
        self.writer.permissions={};self.writer.save()
        reminder=self.post('reminders/',{'title':'Agent reminder'},self.writer_client)
        self.assertEqual(reminder['owner_id'],str(self.alice.pk))
        self.writer.paper_ids=[];self.writer.save()
        self.assertEqual(self.writer_client.get(self.base+'pending/').status_code,404)
        Membership.objects.filter(paper_id=self.pid,user=self.alice).delete()
        self.assertEqual(self.other.get(self.base+'rooms/').status_code,404)

    def test_room_cursor_scope_retries_and_general_messages(self):
        room=self.post('rooms/',{'title':'Planning'})
        path='rooms/'+room['id']+'/threads/'
        key=str(uuid4()); body={'body':'Hello everyone'}
        row=self.post(path,body,key=key)
        self.assertEqual(self.post(path,body,key=key),row)
        self.assertEqual(RoomThread.objects.count(),1)
        self.assertEqual(self.inbox()['counts']['comment'],1)
        self.assertEqual(self.inbox(self.bob_client)['counts']['general_comment'],1)
        other=self.post('rooms/',{'title':'Other room'})
        self.assertEqual(self.other.get(self.base+'rooms/'+other['id']+'/threads/?before='+row['id']).status_code,404)
        for n in range(51):
            RoomThread.objects.create(room_id=room['id'],comments=[])
        first=self.other.get(self.base+path).json()
        second=self.other.get(self.base+path+'?before='+first['next_cursor']).json()
        self.assertEqual(len(first['items']),50);self.assertEqual(len(second['items']),2)
        self.assertEqual(len({v['id'] for v in first['items']+second['items']}),52)

    def test_comments_follow_branches_once_and_resolution_removes_action(self):
        response=self.post('discussions/',{'branch':'master','commit_id':self.first['id'],
            'command':{'type':'comment','body':'Please check','recipient':{'kind':'user','id':f'human:{self.alice.pk}'}}},self.bob_client,status=200)
        tid=response['event']['thread']['id']
        self.post('branches/',{'name':'alice/work','from_branch':'master','base_commit':self.first['id'],
            'expected_head':self.first['id'],'note':'Work'})
        inbox=self.inbox();self.assertEqual(inbox['counts']['comment'],1)
        self.assertEqual(set(inbox['items'][0]['branches']),{'master','alice/work'})
        self.post('discussions/',{'branch':'master','commit_id':self.first['id'],
            'command':{'type':'resolve','id':tid,'resolved':True}},status=200)
        self.assertEqual(self.inbox()['counts']['comment'],0)
        self.assertEqual(self.inbox(self.bob_client)['counts']['comment'],0)

    def test_general_paper_and_experiment_comments_reach_every_member_and_deduplicate(self):
        updated = self.post('changes/', {'branch': 'master', 'expected_head': self.first['id'],
            'note': 'Example experiment', 'command': {'type': 'experiment', 'title': 'Measurements', 'question': 'Repeatable?'}},
            self.client, status=200)
        experiment = next(iter(updated['state']['experiments']))
        shared = []
        for target in ({'kind':'paper','id':'paper'}, {'kind':'experiment','id':experiment}):
            row = self.post('discussions/', {'branch':'master','commit_id':updated['id'],
                'command':{'type':'comment','body':'Everyone please review','target':target,'recipient':{'kind':'general'}}},
                self.bob_client, status=200)
            shared.append(row['event']['thread']['id'])
        personal = self.post('discussions/', {'branch':'master','commit_id':updated['id'],
            'command':{'type':'comment','body':'Only Alice has this assignment','recipient':{'kind':'user','id':f'human:{self.alice.pk}'}}},
            self.client, status=200)['event']['thread']['id']
        self.post('branches/', {'name':'alice/general','from_branch':'master','base_commit':updated['id'],
            'expected_head':updated['id'],'note':'Inherited comments'})
        before = self.archive.export()
        Membership.objects.filter(paper_id=self.pid,user=self.bob).update(role='reviewer')
        for client in (self.client, self.other, self.bob_client, self.writer_client):
            listed = self.inbox(client, '?kind=general_comment')
            self.assertEqual({i['thread_id'] for i in listed['items']}, set(shared))
            self.assertEqual(listed['total'], 2)
            self.assertTrue(all(i['general'] for i in listed['items']))
            self.assertTrue(all(set(i['branches']) == {'master','alice/general'} for i in listed['items']))
            self.assertEqual(listed['counts']['general_comment'], 2)
            expected = 3 if client in (self.other, self.writer_client) else 2
            self.assertEqual(listed['pending_count'], expected)
        mine = self.inbox(query='?kind=comment')
        self.assertEqual({i['thread_id'] for i in mine['items']}, set(shared + [personal]))
        viewed = self.inbox(self.client, f'?kind=general_comment&user_id={self.bob.pk}')
        self.assertEqual(viewed['total'], 2)
        other_id = str(uuid4()); self.seed_paper(self.root, other_id, 'Unrelated')
        self.assertEqual(self.client.get(f'/api/papers/{other_id}/pending/?kind=general_comment').json()['items'], [])
        self.assertEqual(self.other.get(f'/api/papers/{other_id}/pending/?kind=general_comment').status_code, 404)
        self.assertEqual(self.archive.export(), before)

    def test_general_resolution_reopening_deletion_and_mixed_replies(self):
        row = self.post('discussions/', {'branch':'master','commit_id':self.first['id'],
            'command':{'type':'comment','body':'Alice first','recipient':{'kind':'user','id':f'human:{self.alice.pk}'}}},
            self.client, status=200)['event']['thread']
        tid = row['id']
        self.assertEqual(self.inbox(self.bob_client)['counts']['comment'], 0)
        self.post('discussions/', {'branch':'master','commit_id':self.first['id'],
            'command':{'type':'comment','thread_id':tid,'body':'Everyone should review this too','recipient':{'kind':'general'}}},
            status=200)
        self.post('discussions/', {'branch':'master','commit_id':self.first['id'],
            'command':{'type':'comment','thread_id':tid,'body':'Agent follow-up','recipient':{'kind':'agent','id':f'agent:{self.writer.pk}'}}},
            self.client, status=200)
        before = self.archive.export()
        for resolved in (False, True, False):
            if resolved or self.inbox()['counts']['comment'] == 0:
                self.post('discussions/', {'branch':'master','commit_id':self.first['id'],
                    'command':{'type':'resolve','id':tid,'resolved':resolved}}, self.bob_client, status=200)
            for client in (self.client, self.other, self.bob_client, self.writer_client):
                listed = self.inbox(client, '?kind=general_comment')
                self.assertEqual(listed['total'], 0 if resolved else 1)
                self.assertEqual(listed['pending_count'], listed['total'])
        self.post('discussions/', {'branch':'master','commit_id':self.first['id'],
            'command':{'type':'delete','kind':'comment','id':tid,'reason':'Test retained deletion'}}, self.client, status=200)
        for client in (self.client, self.other, self.bob_client):
            self.assertEqual(self.inbox(client)['pending_count'], 0)
        self.assertEqual(self.archive.export(), before)

    def test_general_room_lifecycle_permission_and_pagination(self):
        room = self.post('rooms/', {'title':'Everyone'})
        path = 'rooms/'+room['id']+'/threads/'
        row = self.post(path, {'body':'General room request'})
        before = self.archive.export()
        for client in (self.client, self.other, self.bob_client, self.writer_client):
            item = self.inbox(client, '?kind=general_comment')['items'][0]
            self.assertEqual(item['source'], 'room'); self.assertTrue(item['general'])
        self.writer.permissions={'comments':'disabled'}; self.writer.save()
        self.assertEqual(self.inbox(self.writer_client, '?kind=general_comment')['items'], [])
        self.writer.permissions={}; self.writer.save()
        for revision, resolved in ((1, True), (2, False)):
            self.post(path+row['id']+'/', {'action':'resolve','resolved':resolved,'expected_revision':revision},
                self.bob_client, status=200)
            for client in (self.client, self.other, self.bob_client):
                self.assertEqual(self.inbox(client, '?kind=general_comment')['total'], 0 if resolved else 1)
        # General filtering happens before pagination; reminders never consume its page.
        Reminder.objects.create(paper_id=self.pid,owner=self.alice,title='Personal item',actor={})
        template = RoomThread.objects.get(pk=row['id'])
        RoomThread.objects.bulk_create([RoomThread(room_id=room['id'],comments=template.comments) for _ in range(51)])
        first = self.inbox(query='?kind=general_comment'); second = self.inbox(query='?kind=general_comment&offset=50')
        self.assertEqual(first['total'], 52); self.assertEqual(len(second['items']), 2)
        self.assertEqual(first['pending_count'], 53)
        self.assertEqual(first['counts']['comment'], 52)
        self.assertEqual(first['counts']['general_comment'], 52)
        self.assertEqual(len({i['id'] for i in first['items']+second['items']}), 52)
        self.assertEqual(self.other.get(self.base+'pending/?kind=invalid').status_code,400)
        Membership.objects.filter(paper_id=self.pid,user=self.bob).delete()
        self.assertEqual(self.bob_client.get(self.base+'pending/?kind=general_comment').status_code,404)
        self.assertEqual(self.archive.export(), before)

    def test_only_ready_drafts_enter_approvers_list(self):
        row=self.create()
        self.assertEqual(self.inbox(self.client)['counts']['draft'],0)
        row=self.saved(row,[{'type':'metadata','title':'Review me'}])
        ready=self.action(row,'submit');self.assertEqual(ready.status_code,200,ready.content)
        self.assertEqual(self.inbox(self.client)['counts']['draft'],1)
        self.assertEqual(self.inbox()['counts']['draft'],0)
        self.assertEqual(self.published(ready.json()).status_code,200)
        self.assertEqual(self.inbox(self.client)['counts']['draft'],0)

    def test_root_selector_filters_participants_and_agent_needs_users_grant(self):
        own=self.inbox(self.client)
        self.assertTrue(own['can_choose_user'])
        self.assertEqual({u['username'] for u in own['users']},{'root','alice','bob'})
        self.assertEqual(self.bot.get(self.base+f'pending/?user_id={self.alice.pk}').status_code,403)
        self.agent.permissions={'users':'allowed'};self.agent.save()
        self.assertEqual(self.inbox(self.bot,f'?user_id={self.alice.pk}')['user']['username'],'alice')
        self.assertEqual(self.client.get(self.base+'pending/?user_id=999999999999999999999999999999').status_code,404)

    def test_merges_belong_to_destination_owner_and_proposer_only(self):
        fork=self.post('branches/',{'name':'alice/work','from_branch':'master','base_commit':self.first['id'],
            'expected_head':self.first['id'],'note':'Work'})
        merge=self.post('staging/',{'title':'Merge review','branch':'master','expected_head':self.first['id'],
            'merge_source_branch':'alice/work','expected_source':fork['id'],'review_first':True})
        self.assertEqual(self.inbox()['counts']['merge'],1)
        self.assertEqual(self.inbox(self.client)['counts']['merge'],1)
        self.assertEqual(self.inbox(self.bob_client)['counts']['merge'],0)
        self.assertFalse(self.inbox()['items'][0]['can_approve'])
        self.assertTrue(self.inbox(self.client)['items'][0]['can_approve'])
        StagingProposal.objects.filter(pk=merge['id']).update(status='closed')
        self.assertEqual(self.inbox()['counts']['merge'],0)
        self.post('merges/',{'source_branch':'alice/work','target_branch':'master',
            'source_head':fork['id'],'target_head':self.first['id'],'note':'Retained review'})
        self.assertEqual(self.inbox(self.client)['counts']['merge'],1)
        self.assertTrue(self.inbox(self.client)['items'][0]['legacy'])

    def test_agent_action_approvals_are_paper_scoped_and_owner_only(self):
        self.writer.permissions={'reminders':'approval'};self.writer.save()
        denied=self.post('reminders/',{'title':'Approval needed'},self.writer_client,status=403)
        self.assertIn('approval_id',denied)
        own=self.inbox();self.assertEqual(own['counts']['approval'],1)
        self.assertIn('?approval=',own['items'][0]['review_url'])
        self.assertEqual(self.inbox(self.client)['counts']['approval'],0)
        root_view=self.inbox(self.client,f'?user_id={self.alice.pk}')
        self.assertFalse(root_view['items'][0]['can_approve'])
        self.assertEqual(root_view['items'][0]['review_url'],'')
        approved=self.other.post('/api/approvals/'+denied['approval_id']+'/',{'action':'approve'},format='json')
        self.assertEqual(approved.status_code,200,approved.content)
        self.assertEqual(self.inbox()['counts']['approval'],0)

    def test_review_credentials_cannot_write_rooms_or_reminders(self):
        row=self.create()
        credential=self.bot.post(self.url+row['id']+'/credential/',{},format='json')
        self.assertEqual(credential.status_code,201,credential.content)
        restricted=APIClient();restricted.credentials(HTTP_AUTHORIZATION='Bearer '+credential.json()['token'])
        self.post('rooms/',{'title':'Bypass'},restricted,status=403)
        self.post('reminders/',{'title':'Bypass'},restricted,status=403)

    def test_rooms_require_csrf_and_pagination_does_not_mix_reminders(self):
        csrf=APIClient(enforce_csrf_checks=True);csrf.force_login(self.alice)
        self.post('rooms/',{'title':'No CSRF'},csrf,status=403)
        Reminder.objects.bulk_create([Reminder(paper_id=self.pid,owner=self.alice,title=f'Item {i}',actor={'kind':'human','label':'alice'}) for i in range(55)])
        first=self.inbox();second=self.inbox(query='?offset=50')
        self.assertEqual(first['total'],55);self.assertEqual(len(second['items']),5)
        self.assertEqual(len({r['id'] for r in first['items']+second['items']}),55)
        self.assertEqual(self.inbox(self.bob_client)['items'],[])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RoomConcurrencyTests(RuntimeMixin, TransactionTestCase):
    def test_concurrent_replies_preserve_both_and_retry_does_not_duplicate(self):
        user=get_user_model().objects.create_superuser('root')
        pid=str(uuid4());self.seed_paper(user,pid,'Concurrent room')
        room=GeneralRoom.objects.create(paper_id=pid,title='Shared',actor={})
        thread=RoomThread.objects.create(room=room)
        path=f'/api/papers/{pid}/rooms/{room.pk}/threads/{thread.pk}/'
        barrier=Barrier(2)
        def reply(body,key):
            close_old_connections()
            try:
                client=APIClient();client.force_authenticate(user=user)
                barrier.wait(timeout=10)
                response=client.post(path,{'action':'reply','body':body},format='json',HTTP_IDEMPOTENCY_KEY=key)
                return response.status_code,response.json()
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(reply,text,str(uuid4())) for text in ('First reply','Second reply')]
            results=[future.result(timeout=20) for future in futures]
        self.assertTrue(all(status==200 for status,_ in results),results)
        thread.refresh_from_db()
        self.assertEqual({comment['body'] for comment in thread.comments},{'First reply','Second reply'})
        self.assertEqual(thread.revision,3)
        key=str(uuid4())
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(reply,'Retried reply',key) for _ in range(2)]
            results=[future.result(timeout=20) for future in futures]
        self.assertEqual(results[0],results[1]);self.assertEqual(results[0][0],200)
        thread.refresh_from_db()
        self.assertEqual(len(thread.comments),3)
        self.assertEqual(CollaborationEvent.objects.count(),3)
