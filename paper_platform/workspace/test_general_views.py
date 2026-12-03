from uuid import uuid4

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from .auth import issue_agent
from .models import CollaborationEvent, GeneralRoom, Membership, RoomThread, RoomThreadView, RoomMember
from .test_staging import StagingTestBase


class GeneralConversationTests(StagingTestBase):
    def setUp(self):
        super().setUp()
        self.base = f'/api/papers/{self.pid}/rooms/'
        self.room = GeneralRoom.objects.create(paper_id=self.pid, title='Methods', actor={})
        for user in (self.root,self.alice,self.bob): RoomMember.objects.create(room=self.room,user=user)
        self.path = self.base + str(self.room.pk) + '/threads/'
        self.agent, token = issue_agent(self.alice, 'Alice researcher', [self.pid])
        self.agent_client = APIClient()
        self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        self.bob_client = APIClient(); self.bob_client.force_login(self.bob)

    def comment(self, kind='general', identity=None, body='Shared note'):
        recipient = {'kind': kind, 'label': 'General' if kind == 'general' else 'Recipient'}
        if identity:
            recipient['id'] = identity
        return {'id': str(uuid4()), 'body': body, 'recipient': recipient,
                'actor': {'kind': 'human', 'label': 'Bob'}, 'created_at': '2026-12-01T12:00:00Z'}

    def thread(self, comments=None, **kwargs):
        return RoomThread.objects.create(room=self.room, comments=comments or [self.comment()], **kwargs)

    def get(self, path, client=None):
        response = (client or self.other).get(path)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def view(self, thread, expanded, client=None):
        return (client or self.other).patch(self.path + str(thread.pk) + '/view/',
            {'expanded': expanded}, format='json')

    def test_defaults_are_read_only_and_expansion_is_private_and_durable(self):
        opened, resolved = self.thread(), self.thread(resolved=True)
        before = self.archive.export()
        values = self.get(self.path)['items']
        self.assertTrue(next(t for t in values if t['id'] == str(opened.pk))['expanded'])
        self.assertFalse(next(t for t in values if t['id'] == str(resolved.pk))['expanded'])
        self.assertFalse(RoomThreadView.objects.exists())
        for thread, expanded in ((opened, False), (resolved, True)):
            self.assertEqual(self.view(thread, expanded).status_code, 200)
        another = APIClient(); another.force_login(self.alice)
        self.assertFalse(self.get(self.path + str(opened.pk) + '/', another)['expanded'])
        self.assertTrue(self.get(self.path + str(resolved.pk) + '/', another)['expanded'])
        self.assertTrue(self.get(self.path + str(opened.pk) + '/', self.bob_client)['expanded'])
        self.assertTrue(self.get(self.path + str(opened.pk) + '/', self.client)['expanded'])
        self.assertTrue(self.get(self.path + str(opened.pk) + '/', self.agent_client)['expanded'])
        self.assertEqual(self.view(opened, False).status_code, 200)
        self.assertEqual(RoomThreadView.objects.count(), 2)
        opened.refresh_from_db(); self.assertEqual(opened.revision, 1)
        self.assertFalse(CollaborationEvent.objects.exists())
        self.assertEqual(self.archive.export(), before)

    def test_legacy_writes_are_retired_and_saved_views_remain_private(self):
        thread=self.thread()
        self.assertEqual(self.view(thread,True).status_code,200)
        response=self.bob_client.post(self.path+str(thread.pk)+'/',
            {'action':'resolve','resolved':True,'expected_revision':1},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,410)
        self.assertTrue(self.get(self.path+str(thread.pk)+'/')['expanded'])
        self.assertFalse(CollaborationEvent.objects.exists())

    def test_visibility_writes_validate_membership_identity_boolean_and_csrf(self):
        thread = self.thread()
        path = self.path + str(thread.pk) + '/view/'
        for body in ({}, {'expanded': 1}, {'expanded': 'false'}, {'expanded': False, 'user_id': self.bob.pk}):
            self.assertEqual(self.other.patch(path, body, format='json').status_code, 400)
        self.assertEqual(self.view(thread, False, self.agent_client).status_code, 403)
        self.assertIn(self.view(thread, False, APIClient()).status_code, (401, 403))
        csrf = APIClient(enforce_csrf_checks=True); csrf.force_login(self.alice)
        self.assertEqual(self.view(thread, False, csrf).status_code, 403)
        other_room = GeneralRoom.objects.create(paper_id=self.pid, title='Other', actor={})
        wrong = self.base + str(other_room.pk) + f'/threads/{thread.pk}/view/'
        self.assertEqual(self.other.patch(wrong, {'expanded': False}, format='json').status_code, 404)
        Membership.objects.filter(paper_id=self.pid, user=self.bob).delete()
        self.assertEqual(self.view(thread, False, self.bob_client).status_code, 404)
        self.assertFalse(RoomThreadView.objects.exists())

    def test_nonmember_root_cannot_read_legacy_threads_or_private_views(self):
        thread=self.thread()
        RoomMember.objects.filter(room=self.room,user=self.root).delete()
        self.assertEqual(self.client.get(self.path).status_code,404)
        self.assertEqual(self.client.get(self.path+str(thread.pk)+'/').status_code,404)
        self.assertEqual(self.view(thread,False,self.client).status_code,404)

    def test_legacy_thread_pagination_and_filters_remain_available_to_members(self):
        target=self.thread([self.comment('user',f'human:{self.alice.pk}')])
        RoomThread.objects.bulk_create([RoomThread(room=self.room,resolved=True,comments=[self.comment()]) for _ in range(55)])
        RoomThread.objects.bulk_create([RoomThread(room=self.room,comments=[self.comment()]) for _ in range(55)])
        self.assertEqual([t['id'] for t in self.get(self.path+'?tagged=1')['items']],[str(target.pk)])
        first=self.get(self.path+'?hide_resolved=1')
        RoomThread.objects.filter(pk=first['next_cursor']).update(resolved=True)
        second=self.get(self.path+'?hide_resolved=1&before='+first['next_cursor'])
        self.assertEqual(len(second['items']),6)
        for query in ('?hide_resolved=bad','?tagged=2'):
            self.assertEqual(self.other.get(self.path+query).status_code,400)

    def test_list_fetches_personal_views_in_one_query(self):
        RoomThread.objects.bulk_create([RoomThread(room=self.room, comments=[self.comment()]) for _ in range(25)])
        with CaptureQueriesContext(connection) as queries:
            self.get(self.path)
        personal_queries = [q['sql'] for q in queries if 'workspace_roomthreadview' in q['sql']]
        self.assertEqual(len(personal_queries), 1)
