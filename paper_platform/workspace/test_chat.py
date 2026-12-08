import copy
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APIClient

from .auth import issue_agent
from .models import AgentService, ChatConversation, ChatJob, ChatMessage, ChatApproval, EditorDraft, Membership
from .test_staging import StagingTestBase


class ChatTests(StagingTestBase):
    def test_worker_protocol_is_additive_and_legacy_registration_still_works(self):
        response = self.bot.get('/api/capabilities/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['agent_worker'], {'protocols': [1]})
        self.assertEqual(data['actor']['id'], 'agent:'+str(self.agent.pk))
        self.assertIn('permissions', data)
        self.assertIn('capabilities', data)
        # setUp registered using the unchanged 0.28 request, with no version field.
        chat = self.new_chat()
        job = self.claim()
        self.assertEqual(job['chat_id'], chat['id'])
        self.event(job, 'session', session_id='legacy-native-session')
        self.event(job, 'complete', body='Legacy client remains compatible')

    def setUp(self):
        super().setUp()
        self.instance = str(uuid4())
        self.service_id = str(uuid4())
        self.base = f'/api/papers/{self.pid}/'
        self.services = '/api/chat/services/'
        self.register()

    def send(self, url, body, client=None, status=200, method='post', identity=None):
        result = getattr(client or self.client, method)(url, body, format='json',
                     HTTP_IDEMPOTENCY_KEY=identity or str(uuid4()))
        self.assertEqual(result.status_code, status, result.content)
        return result.json()

    def register(self, **updates):
        return self.send(self.services, {'id': self.service_id, 'instance': self.instance,
            'provider': 'codex', 'label': 'Research', 'machine': 'test-host', 'working_directory': '/tmp/work',
            'runtime_ready': True, **updates}, self.bot, status=201)

    def new_chat(self, **updates):
        return self.send(self.base+'chat/', {'service_id': self.service_id, 'branch': 'master', **updates}, status=201)

    def claim(self):
        return self.send(self.services+self.service_id+'/claim/', {'instance': self.instance}, self.bot)['job']

    def event(self, job, action, status=200, **updates):
        return self.send('/api/chat/jobs/'+job['id']+'/', {'claim': job['claim'], 'instance': self.instance,
            'action': action, 'event_id': str(uuid4()), **updates}, self.bot, status=status)

    def initialized(self):
        chat = self.new_chat()
        job = self.claim()
        self.event(job, 'session', session_id=str(uuid4()))
        self.event(job, 'complete', body='Ready')
        return chat

    def ask(self, chat, **updates):
        return self.send(self.base+f'chat/{chat["id"]}/messages/', {'body': 'Help with this paper', **updates}, status=201)

    def runtime(self, job):
        bot = APIClient(); bot.credentials(HTTP_AUTHORIZATION='Bearer '+job['token'])
        return bot

    def draft(self, **updates):
        return self.send(self.base+'drafts/', {'kind': 'paper', 'branch': 'master',
            'base_commit': self.first['id'], 'payload': {'document': {'format': 'latex', 'title': '',
                'body': '\\thisIsBroken{'}, 'compile_error': 'undefined control sequence'}, **updates}, status=201)

    def test_conversations_are_private_even_from_root_and_other_agents(self):
        chat = self.new_chat()
        path = self.base+'chat/'+chat['id']+'/'
        self.assertEqual(self.other.get(path).status_code, 404)
        self.assertEqual(self.other.get(self.base+'chat/').json()['items'], [])
        other, token = issue_agent(self.root, 'Another agent', [self.pid])
        client = APIClient(); client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(client.get(path).status_code, 404)
        self.assertEqual(self.other.get(self.services).json()['items'], [])
        self.assertEqual(APIClient().get(path).status_code, 401)
        ChatConversation.objects.filter(pk=chat['id']).update(owner=self.alice)
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_creation_retries_sessions_and_message_pagination(self):
        identity = str(uuid4())
        body = {'service_id': self.service_id, 'branch': 'master'}
        a = self.send(self.base+'chat/', body, status=201, identity=identity)
        b = self.send(self.base+'chat/', body, status=201, identity=identity)
        self.assertEqual(a['id'], b['id']); self.assertEqual(ChatJob.objects.count(), 1)
        self.send(self.base+'chat/', {**body, 'title': 'changed'}, status=409, identity=identity)
        chat = ChatConversation.objects.get(pk=a['id'])
        ChatMessage.objects.bulk_create([ChatMessage(conversation=chat, role='user', body=str(i), event_id=uuid4()) for i in range(75)])
        path = self.base+f'chat/{a["id"]}/messages/'
        recent = self.client.get(path).json()
        self.assertEqual(len(recent['items']), 50); self.assertTrue(recent['has_more'])
        older = self.client.get(path+f'?before={recent["items"][0]["id"]}').json()
        self.assertEqual(len(older['items']), 25); self.assertFalse(older['has_more'])
        self.assertEqual(older['items'][0]['body'], '0')

    def test_service_single_claim_and_expired_lease_requires_explicit_resume(self):
        chat = self.initialized()
        self.ask(chat); job = self.claim()
        self.assertIsNone(self.claim())
        runtime = self.runtime(job)
        self.assertEqual(runtime.get('/api/chat/context/').status_code, 200)
        ChatJob.objects.filter(pk=job['id']).update(lease_until=timezone.now()-timedelta(seconds=1))
        self.assertEqual(runtime.get(self.base).status_code, 401)
        self.client.get(self.base+'chat/')
        self.assertEqual(ChatJob.objects.get(pk=job['id']).status, 'interrupted')
        self.assertIsNone(self.claim())
        self.send(self.base+f'chat/{chat["id"]}/jobs/{job["id"]}/', {'action': 'retry'}, status=400)
        self.send(self.base+f'chat/{chat["id"]}/jobs/{job["id"]}/', {'action': 'retry', 'confirmed': True})
        resumed = self.claim()
        self.assertEqual(resumed['id'], job['id']); self.assertNotEqual(resumed['claim'], job['claim'])
        self.event(job, 'complete', status=409, body='Late response')

    def test_initialization_reports_real_session_and_cannot_mutate_paper(self):
        chat = self.new_chat(); job = self.claim(); runtime = self.runtime(job)
        self.event(job, 'complete', status=409, body='Ready without a session')
        self.assertEqual(runtime.post(self.url, {'title': 'Escape'}, format='json').status_code, 403)
        identity = str(uuid4())
        self.event(job, 'session', session_id=identity)
        self.event(job, 'complete', body='Ready')
        self.assertEqual(self.client.get(self.base+f'chat/{chat["id"]}/').json()['session_id'], identity)
        self.assertEqual(runtime.get(self.base).status_code, 401)

    def test_approval_requires_human_owner_and_exact_live_claim(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        approval = self.event(job, 'approval', status=201, runtime_id='command-1',
            payload={'command': 'python chart.py', 'cwd': '/tmp/work'}, kind='permission')
        path = self.base+f'chat/{chat["id"]}/approvals/{approval["id"]}/'
        self.send(path, {'decision': 'allow'}, self.bot, status=403)
        self.send(path, {'decision': 'allow'}, self.other, status=404)
        self.send(path, {'decision': 'allow'})
        self.assertEqual(self.event(job, 'status')['approvals'][0]['status'], 'allow')
        self.send(path, {'decision': 'allow'})
        self.send(path, {'decision': 'deny'}, status=409)
        other = self.event(job, 'approval', status=201, runtime_id='command-2', payload={'command': 'other'})
        ChatApproval.objects.filter(pk=other['id']).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.send(self.base+f'chat/{chat["id"]}/approvals/{other["id"]}/', {'decision': 'allow'}, status=409)

    def test_answer_history_retains_each_question_and_answer_exactly_once(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        questions = [{'id': 'dataset', 'question': 'Which dataset should I use?'},
                     {'id': 'method', 'question': 'Which method?', 'options': [{'label': 'Method A'}]}]
        approval = self.event(job, 'approval', status=201, runtime_id='input-history', kind='input',
                              payload={'questions': questions})
        path = self.base+f'chat/{chat["id"]}/approvals/{approval["id"]}/'
        decision = {'decision': 'answer', 'answer': {'dataset': 'Dataset B\nUse both samples.', 'method': 'Method A'}}
        self.send(path, decision)
        self.send(path, decision)
        self.send(path, {'decision': 'answer', 'answer': {'dataset': 'Different'}}, status=409)
        messages_path = self.base+f'chat/{chat["id"]}/messages/'
        history = self.client.get(messages_path).json()['items']
        exchanges = [m for m in history if 'input_exchange' in m['metadata']]
        self.assertEqual(len(exchanges), 1)
        message = exchanges[0]
        self.assertEqual(message['role'], 'user')
        self.assertIn('Which dataset should I use?', message['body'])
        self.assertIn('Dataset B\nUse both samples.', message['body'])
        self.assertIn('Which method?', message['body'])
        self.assertIn('Method A', message['body'])
        self.assertEqual(message['metadata']['input_exchange']['questions'][0]['answer'], decision['answer']['dataset'])
        self.assertEqual(self.event(job, 'status')['approvals'][0]['answer'], decision['answer'])
        self.event(job, 'complete', body='Done')
        self.assertEqual(self.client.get(messages_path).json()['items'][-2], message)
        self.assertEqual(self.other.get(messages_path).status_code, 404)
        other_agent, token = issue_agent(self.root, 'Unrelated worker', [self.pid])
        other = APIClient(); other.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(other.get(messages_path).status_code, 404)

    def test_legacy_answer_history_is_recovered_without_writes_or_changed_cursors(self):
        from uuid import uuid5, NAMESPACE_URL
        chat = self.initialized(); self.ask(chat); job = self.claim()
        approval = self.event(job, 'approval', status=201, runtime_id='old-input', kind='input',
                              payload={'questions': [{'id': 'q', 'question': 'Use the retained results?'}]})
        item = ChatApproval.objects.get(pk=approval['id'])
        item.status = 'answer'; item.answer = {'q': 'Yes, the original results.'}; item.save()
        original = ChatMessage.objects.create(conversation_id=chat['id'], job_id=job['id'], role='system',
            body='You answered the agent.', event_id=uuid5(NAMESPACE_URL, 'approval:'+str(item.pk)))
        before = list(ChatMessage.objects.values())
        path = self.base+f'chat/{chat["id"]}/messages/'
        result = self.client.get(path+f'?after={original.pk-1}').json()['items']
        self.assertEqual(len(result), 1); self.assertEqual(result[0]['id'], original.pk)
        self.assertIn('Use the retained results?', result[0]['body'])
        self.assertIn('Yes, the original results.', result[0]['body'])
        self.assertEqual(list(ChatMessage.objects.values()), before)
        self.assertFalse(self.client.get(path+f'?after={original.pk}').json()['items'])

    def test_private_answer_is_not_duplicated_into_visible_chat_history(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        approval = self.event(job, 'approval', status=201, runtime_id='private-input', kind='input',
            payload={'questions': [{'id': 'q', 'question': 'Private value?', 'isSecret': True}]})
        path = self.base+f'chat/{chat["id"]}/approvals/{approval["id"]}/'
        self.send(path, {'decision': 'answer', 'answer': {'q': 'illustrative-private-input'}})
        result = self.client.get(self.base+f'chat/{chat["id"]}/messages/').json()['items'][-1]
        self.assertIn('[Private answer]', result['body'])
        self.assertNotIn('illustrative-private-input', str(result))
        self.assertEqual(self.event(job, 'status')['approvals'][0]['answer']['q'], 'illustrative-private-input')

    def test_recent_draft_display_preference_merges_current_state_and_is_private(self):
        from unittest.mock import patch
        from . import chat as chat_module
        chat = self.initialized(); path = self.base+f'chat/{chat["id"]}/'
        stale = ChatConversation.objects.select_related('service__agent').get(pk=chat['id'])
        self.send(path, {'client_state': {'recent_drafts_collapsed': True}}, method='patch')
        # Simulate a composer request having read the conversation before collapse saved.
        with patch.object(chat_module, 'conversation', return_value=stale):
            self.send(path, {'client_state': {'composer': 'Keep this unsent message'}}, method='patch')
        state = self.client.get(path).json()['client_state']
        self.assertTrue(state['recent_drafts_collapsed'])
        self.assertEqual(state['composer'], 'Keep this unsent message')
        self.send(path, {'client_state': {'recent_drafts_collapsed': 'yes'}}, method='patch', status=400)
        self.send(path, {'client_state': {'recent_drafts_collapsed': False}}, self.other, method='patch', status=404)
        self.send(path, {'client_state': {'recent_drafts_collapsed': False}}, self.bot, method='patch', status=403)
        self.send(path, {'client_state': {'recent_drafts_collapsed': False}}, method='patch')
        self.assertFalse(self.client.get(path).json()['client_state']['recent_drafts_collapsed'])
        self.assertEqual(self.client.get(path).json()['client_state']['composer'], 'Keep this unsent message')

    def test_sqlite_heartbeat_reserves_write_before_read_and_rejects_old_instances(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        if connection.vendor != 'sqlite':
            self.skipTest('SQLite writer reservation regression')
        with CaptureQueriesContext(connection) as queries:
            self.send(self.services+self.service_id+'/', {'instance': self.instance, 'runtime_ready': True}, self.bot)
        statements = [q['sql'] for q in queries.captured_queries if '"workspace_agentservice"' in q['sql']]
        self.assertTrue(statements[0].lstrip().startswith('UPDATE'), statements)
        before = AgentService.objects.get(pk=self.service_id).last_seen
        self.send(self.services+self.service_id+'/', {'instance': str(uuid4()), 'runtime_ready': True}, self.bot, status=409)
        self.assertEqual(AgentService.objects.get(pk=self.service_id).last_seen, before)

    def test_cancellation_revokes_runtime_and_waits_for_worker_release(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        self.send(self.base+f'chat/{chat["id"]}/jobs/{job["id"]}/', {'action': 'cancel'})
        self.assertEqual(self.runtime(job).get(self.base).status_code, 401)
        self.ask(chat)
        self.assertIsNone(self.claim())
        self.event(job, 'release')
        self.assertIsNotNone(self.claim())

    def test_initialization_reads_paper_and_experiments_without_write_access(self):
        proposal = self.saved(self.create(), [
            {'type': 'experiment', 'title': 'Context experiment', 'question': 'Does it work?'},
            {'type': 'paper', 'document': {'format': 'markdown', 'title': 'Context paper', 'body': 'Initial source text.'}},
        ])
        self.assertEqual(self.published(self.action(proposal, 'submit').json()).status_code, 200)
        self.new_chat()
        job = self.claim()
        runtime = self.runtime(job)
        record = runtime.get(self.base, {'branch': job['context']['branch'], 'commit': job['context']['base_commit']})
        self.assertEqual(record.status_code, 200)
        state = record.json()['state']
        self.assertEqual(state['manuscript']['source']['body'], 'Initial source text.')
        self.assertEqual(next(iter(state['experiments'].values()))['title'], 'Context experiment')
        self.assertEqual(runtime.post(self.base+'edit/', {}, format='json').status_code, 403)
        self.assertEqual(runtime.post(self.url, {}, format='json').status_code, 403)

    def test_chat_cannot_disable_review_without_explicit_commit_permission(self):
        chat = self.initialized()
        service = self.client.get(self.services).json()['items'][0]
        self.assertFalse(service['can_commit_without_review'])
        message = self.ask(chat, review_first=False)
        self.assertTrue(message['review_first'])
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        self.assertTrue(self.client.get(self.services).json()['items'][0]['can_commit_without_review'])
        self.assertFalse(self.ask(chat, review_first=False)['review_first'])
        self.assertTrue(self.ask(chat, review_first=True)['review_first'])

    def test_commit_enabled_agent_can_only_edit_attached_paper_or_experiment_buffer(self):
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        chat = self.initialized()
        before = self.archive.head()['id']
        for kind in ('paper', 'experiment'):
            with self.subTest(kind=kind):
                payload = {'document': {'format': 'latex', 'title': 'Draft', 'body': '\\broken{'}} if kind == 'paper' else {
                    'fields': {'title': 'Draft experiment', 'metrics': '', 'tab_ids': []},
                    'scripts': [], 'uploads': {}, 'evidence': {'subsections': [], 'reproductions': {}}}
                draft = self.draft(kind=kind, payload=payload)
                message = self.ask(chat, review_first=False, context={'branch': 'master', 'base_commit': before,
                    'draft_id': draft['id'], 'draft_revision': draft['revision']})
                self.assertTrue(message['review_first'])
                job = self.claim(); runtime = self.runtime(job)
                field = 'document' if kind == 'paper' else 'fields'
                payload[field]['title'] = 'Agent changed the open draft'
                path = self.base+f'drafts/{draft["id"]}/'
                saved = self.send(path, {'expected_revision': draft['revision'], 'payload': payload}, runtime, method='patch')
                self.assertEqual(saved['payload'][field]['title'], 'Agent changed the open draft')
                self.assertEqual(runtime.post(self.base+'edit/', {}, format='json').status_code, 403)
                self.assertEqual(runtime.post(self.base+'changes/', {}, format='json').status_code, 403)
                self.assertEqual(runtime.post(self.url, {}, format='json').status_code, 403)
                self.assertEqual(self.archive.head()['id'], before)
                self.event(job, 'complete', body='Draft updated without a commit')

    def test_draft_accepts_broken_latex_rejects_stale_saves_and_is_request_scoped(self):
        before = self.archive.head()['id']
        draft = self.draft(); other = self.draft()
        self.assertEqual(self.other.get(self.base+f'drafts/{draft["id"]}/').status_code, 404)
        chat = self.initialized()
        self.ask(chat, context={'branch': 'master', 'base_commit': before, 'draft_id': draft['id'], 'draft_revision': 1})
        job = self.claim(); runtime = self.runtime(job)
        path = self.base+f'drafts/{draft["id"]}/'
        self.assertEqual(runtime.get(path).status_code, 200)
        self.assertEqual(runtime.get(self.base+f'drafts/{other["id"]}/').status_code, 403)
        self.assertEqual(runtime.post(self.url, {}, format='json').status_code, 403)
        payload = copy.deepcopy(draft['payload']); payload['document']['body'] = 'Human edits'
        saved = self.send(path, {'expected_revision': 1, 'payload': payload}, method='patch')
        self.assertEqual(saved['revision'], 2)
        self.send(path, {'expected_revision': 1, 'payload': draft['payload']}, runtime, method='patch', status=409)
        payload['document']['body'] += '\nAgent addition'
        self.send(path, {'expected_revision': 2, 'payload': payload}, runtime, method='patch')
        self.assertEqual(self.archive.head()['id'], before)
        self.send(path, {'expected_revision': 3, 'closed': True}, runtime, method='patch', status=403)
        self.send(path, {'expected_revision': 3, 'closed': True}, method='patch')
        self.send(path, {'expected_revision': 4, 'payload': payload}, runtime, method='patch', status=409)

    def test_chat_review_cannot_bypass_staging_or_gain_long_lived_token(self):
        chat = self.initialized(); self.ask(chat, review_first=True)
        job = self.claim(); runtime = self.runtime(job)
        self.assertEqual(runtime.post(self.base+'edit/', {}, format='json').status_code, 403)
        body = {'title': 'Whole update', 'branch': 'master', 'expected_head': self.archive.head()['id'], 'review_first': False}
        self.send(self.url, body, runtime, status=403)
        row = self.send(self.url, {**body, 'review_first': True}, runtime, status=201)
        self.assertEqual(ChatJob.objects.get(pk=job['id']).proposal_id, __import__('uuid').UUID(row['id']))
        self.send(self.url+row['id']+'/credential/', {}, runtime, status=403)
        self.send(self.url+row['id']+'/', {'action': 'publish'}, runtime, status=403)
        self.send(self.services, {}, runtime, status=403)

    def test_agent_revocation_membership_and_service_disconnection(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        runtime = self.runtime(job)
        AgentService.objects.filter(pk=self.service_id).update(last_seen=timezone.now()-timedelta(seconds=60))
        data = self.client.get(self.base+'chat/').json()
        self.assertEqual(data['services'][0]['status'], 'disconnected')
        self.agent.active = False; self.agent.save()
        self.assertEqual(runtime.get('/api/chat/context/').status_code, 401)
        self.send(self.base+f'chat/{chat["id"]}/messages/', {'body': 'Denied'}, status=403)
        Membership.objects.filter(user=self.root, paper_id=self.pid).delete()
        self.assertEqual(self.client.get(self.base+f'chat/{chat["id"]}/').status_code, 404)

    def test_chat_state_archive_and_pause_do_not_lose_history(self):
        chat = self.initialized(); self.ask(chat)
        path = self.base+f'chat/{chat["id"]}/'
        self.send(path, {'title': 'Renamed', 'paused': True, 'client_state': {'composer': 'Unsent', 'scroll': 42}}, method='patch')
        self.assertIsNone(self.claim())
        self.send(path, {'archived': True}, method='patch')
        self.assertEqual(self.client.get(self.base+'chat/').json()['items'], [])
        row = self.client.get(self.base+'chat/?archived=1').json()['items'][0]
        self.assertEqual(row['client_state']['composer'], 'Unsent')
        self.assertEqual(row['title'], 'Renamed')
        self.send(path, {'archived': False, 'paused': False}, method='patch')
        self.assertEqual(self.client.get(path+'messages/').json()['items'][-1]['role'], 'user')
        self.assertIsNotNone(self.claim())

    def test_direct_request_groups_paper_section_experiment_into_one_commit(self):
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        chat = self.initialized(); self.ask(chat, review_first=False)
        job = self.claim(); runtime = self.runtime(job)
        identity = str(uuid4())
        body = {'title': 'Related changes', 'branch': 'master', 'expected_head': self.first['id'], 'review_first': False}
        row = self.send(self.url, body, runtime, status=201, identity=identity)
        retried = self.send(self.url, body, runtime, status=201, identity=identity)
        self.assertEqual(retried['id'], row['id'])
        row = self.action(row, 'save', client=runtime, commands=[{'type': 'tab', 'title': 'Results'}]).json()
        section = next(iter(row['state']['tabs']))
        changed = self.action(row, 'save', client=runtime, commands=[
            {'type': 'paper', 'document': {'format': 'markdown', 'title': 'Combined result', 'body': '## Results\nSee comparison.'}},
            {'type': 'experiment', 'title': 'Comparison', 'question': 'What changed?', 'tab_ids': [section]}])
        self.assertEqual(changed.status_code, 200, changed.content)
        published = self.published(changed.json(), runtime)
        self.assertEqual(published.status_code, 200, published.content)
        head = self.archive.head()
        self.assertEqual(head['parent'], self.first['id'])
        self.assertEqual(head['state']['title'], 'Combined result')
        self.assertEqual(next(iter(head['state']['experiments'].values()))['tab_ids'], [section])
        self.event(job, 'complete', body='Published')
        self.assertEqual(runtime.get(self.base).status_code, 401)

    def test_cancelled_dead_worker_slot_expires_without_replaying_work(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        self.send(self.base+f'chat/{chat["id"]}/jobs/{job["id"]}/', {'action': 'cancel'})
        self.event(job, 'progress', detail='Late update', status=409)
        ChatJob.objects.filter(pk=job['id']).update(lease_until=timezone.now()-timedelta(seconds=1))
        self.ask(chat, body='Different request')
        next_job = self.claim()
        self.assertNotEqual(job['id'], next_job['id'])
        self.assertEqual(ChatJob.objects.get(pk=job['id']).status, 'cancelled')

    def test_worker_can_start_chat_but_service_takeover_and_provider_change_are_rejected(self):
        row = self.send(self.base+'chat/', {'service_id': self.service_id, 'branch': 'master'}, self.bot, status=201)
        self.assertEqual(row['service_id'], self.service_id)
        self.send(self.services, {'id': self.service_id, 'instance': str(uuid4()),
            'provider': 'codex', 'label': 'Other', 'machine': 'host', 'working_directory': '/tmp'}, self.bot, status=409)
        self.send(self.services, {'id': self.service_id, 'instance': self.instance,
            'provider': 'claude', 'label': 'Other', 'machine': 'host', 'working_directory': '/tmp'}, self.bot, status=409)

    def test_clean_stop_allows_immediate_restart_and_fences_old_instance(self):
        chat = self.initialized()
        original_session = ChatConversation.objects.get(pk=chat['id']).session_id
        path = self.services+self.service_id+'/'
        stopped = self.send(path, {'instance': self.instance, 'action': 'stop'}, self.bot)
        self.assertEqual(stopped['status'], 'disconnected')
        self.assertIsNotNone(AgentService.objects.get(pk=self.service_id).stopped_at)
        self.send(path, {'instance': self.instance, 'runtime_ready': True}, self.bot, status=409)
        self.send(path, {'instance': self.instance, 'action': 'stop'}, self.bot)  # idempotent
        old = self.instance
        self.instance = str(uuid4())
        self.register()
        self.assertIsNone(AgentService.objects.get(pk=self.service_id).stopped_at)
        self.assertEqual(ChatConversation.objects.get(pk=chat['id']).session_id, original_session)
        self.send(path, {'instance': old, 'action': 'stop'}, self.bot, status=409)
        self.send(path, {'instance': old, 'runtime_ready': True}, self.bot, status=409)

    def test_clean_stop_interrupts_work_and_revokes_approval_without_replaying_it(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        approval = self.event(job, 'approval', status=201, runtime_id='pending-on-exit',
                              kind='permission', payload={'command': 'python chart.py'})
        self.send(self.services+self.service_id+'/', {'instance': self.instance, 'action': 'stop'}, self.bot)
        stopped = ChatJob.objects.get(pk=job['id'])
        self.assertEqual(stopped.status, 'interrupted')
        self.assertIsNone(stopped.token_hash)
        self.assertIsNone(AgentService.objects.get(pk=self.service_id).active_job)
        self.assertEqual(ChatApproval.objects.get(pk=approval['id']).status, 'expired')
        self.assertEqual(self.runtime(job).get(self.base).status_code, 401)
        self.instance = str(uuid4()); self.register()
        self.assertIsNone(self.claim())
        self.assertEqual(ChatJob.objects.get(pk=job['id']).attempt, 1)

    def test_runtime_not_ready_is_still_a_connected_worker_until_shutdown(self):
        path = self.services+self.service_id+'/'
        self.send(path, {'instance': self.instance, 'runtime_ready': False, 'error': 'Sign in locally'}, self.bot)
        self.send(self.services, {'id': self.service_id, 'instance': str(uuid4()),
            'provider': 'codex', 'label': 'Other', 'machine': 'host', 'working_directory': '/tmp'}, self.bot, status=409)
        self.send(path, {'instance': self.instance, 'runtime_ready': False,
                        'error': 'Worker stopped. Start it to receive messages.'}, self.bot)
        self.instance = str(uuid4())
        self.assertEqual(self.register()['status'], 'ready')

    def test_experiment_drafts_allow_incomplete_values_but_require_renderable_shapes(self):
        payload = {'fields': {'title': '', 'metrics': '{unfinished', 'tab_ids': []},
                   'scripts': [], 'uploads': {}, 'evidence': {'subsections': [], 'reproductions': {}}}
        body = {'kind': 'experiment', 'branch': 'master', 'base_commit': self.first['id'], 'payload': payload}
        draft = self.send(self.base+'drafts/', body, status=201)
        payload['evidence']['subsections'] = [{'id': str(uuid4()), 'title': '', 'explanation': '', 'charts': [],
            'tables': [{'id': str(uuid4()), 'title': '', 'explanation': '', 'reproduction_id': '',
                        'columns': [{'name': '', 'unit': ''}], 'rows': [['']], 'source': None}]}]
        identity = str(uuid4()); path = self.base+f'drafts/{draft["id"]}/'
        body = {'expected_revision': 1, 'payload': payload}
        self.send(path, body, method='patch', identity=identity)
        retry = self.send(path, body, method='patch', identity=identity)
        self.assertEqual(retry['revision'], 2)
        payload['evidence']['subsections'][0]['tables'][0]['rows'] = 'broken'
        self.send(path, {'expected_revision': 2, 'payload': payload}, method='patch', status=400)
        self.assertEqual(EditorDraft.objects.get(pk=draft['id']).revision, 2)

    def test_completion_retry_is_exactly_once_and_large_attachment_is_rejected(self):
        chat = self.initialized(); self.ask(chat); job = self.claim()
        body = {'claim': job['claim'], 'instance': self.instance, 'action': 'complete',
                'event_id': str(uuid4()), 'body': 'One retained reply'}
        for _ in range(2):
            self.send('/api/chat/jobs/'+job['id']+'/', body, self.bot)
        self.assertEqual(ChatMessage.objects.filter(body='One retained reply').count(), 1)
        self.send(self.base+f'chat/{chat["id"]}/messages/', {'body': 'Read input',
            'context': {'attachments': [{'name': 'data.csv', 'text': 'a'*256001}]}}, status=400)

    def test_uploads_stored_once_and_idle_polls_do_not_repeat_binary_data(self):
        import base64, hashlib
        from .models import EditorDraftUpload
        content = b'run,score\nA,0.8\n'; identity = hashlib.sha256(content).hexdigest()
        upload = {'sha256': identity, 'content_base64': base64.b64encode(content).decode()}
        payload = {'fields': {'title': 'Draft', 'tab_ids': []}, 'scripts': [],
            'uploads': {identity: upload}, 'evidence': {'subsections': [], 'reproductions': {}}}
        draft = self.send(self.base+'drafts/', {'kind': 'experiment', 'branch': 'master',
            'base_commit': self.first['id'], 'payload': payload}, status=201)
        path = self.base+f'drafts/{draft["id"]}/'
        payload['fields']['title'] = 'Edited title'
        self.send(path, {'expected_revision': 1, 'payload': payload}, method='patch')
        row = EditorDraft.objects.get(pk=draft['id'])
        self.assertEqual(EditorDraftUpload.objects.filter(draft=row).count(), 1)
        self.assertNotIn('content_base64', row.payload['uploads'][identity])
        self.assertTrue(all('content_base64' not in v.payload['uploads'][identity] for v in row.versions.all()))
        self.assertEqual(self.client.get(path).json()['payload']['uploads'][identity], upload)
        self.assertEqual(self.client.get(path+'?after_revision=2').json(), {'unchanged': True, 'revision': 2, 'closed': False})
        chat = self.initialized()
        self.ask(chat, context={'draft_id': draft['id'], 'draft_revision': 2})
        job = self.claim()
        self.assertNotIn('draft_snapshot', job['context'])
        context = self.runtime(job).get('/api/chat/context/').json()['job']['context']
        self.assertEqual(context['draft_snapshot']['uploads'][identity], upload)
        detail = self.client.get(self.base+f'chat/{chat["id"]}/').json()
        self.assertNotIn('draft_snapshot', detail['job']['context'])

    def test_locked_draft_save_rolls_back_and_retries_once_without_duplicate_history(self):
        import sqlite3
        from unittest.mock import patch
        from django.db import OperationalError
        from django.db.models import QuerySet
        draft = self.draft()
        path = self.base+f'drafts/{draft["id"]}/'
        payload = copy.deepcopy(draft['payload']); payload['document']['body'] = 'Corrected draft'
        body = {'expected_revision': 1, 'payload': payload}
        identity = str(uuid4())
        original, attempts = QuerySet.update, []
        def interrupted(query, **values):
            result = original(query, **values)
            if query.model is EditorDraft and 'revision' in values:
                attempts.append(1)
                if len(attempts) == 1:
                    cause = sqlite3.OperationalError('database is locked')
                    cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
                    raise OperationalError('database is locked') from cause
            return result
        with patch.object(QuerySet, 'update', interrupted), patch('workspace.chat.time.sleep'):
            result = self.send(path, body, method='patch', identity=identity)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(result['revision'], 2)
        self.assertEqual(result['payload'], payload)
        self.assertEqual(self.send(path, body, method='patch', identity=identity)['revision'], 2)
        self.assertEqual(EditorDraft.objects.get(pk=draft['id']).versions.count(), 2)

    def test_persistent_draft_lock_returns_a_retryable_conflict_without_saving(self):
        import sqlite3
        from unittest.mock import patch
        from django.db import OperationalError
        from django.db.models import QuerySet
        draft = self.draft(); path = self.base+f'drafts/{draft["id"]}/'
        original, attempts = QuerySet.update, []
        def locked(query, **values):
            if query.model is EditorDraft and 'revision' in values:
                attempts.append(1)
                cause = sqlite3.OperationalError('database table is locked')
                cause.sqlite_errorcode = sqlite3.SQLITE_LOCKED
                raise OperationalError('database table is locked') from cause
            return original(query, **values)
        with patch.object(QuerySet, 'update', locked), patch('workspace.chat.time.sleep'):
            self.send(path, {'expected_revision': 1, 'payload': draft['payload']}, method='patch', status=409)
        self.assertEqual(len(attempts), 3)
        row = EditorDraft.objects.get(pk=draft['id'])
        self.assertEqual(row.revision, 1)
        self.assertEqual(row.versions.count(), 1)

    def test_lock_retry_cannot_overwrite_an_intervening_editor_revision(self):
        import sqlite3
        from unittest.mock import patch
        from django.db import OperationalError
        from django.db.models import QuerySet
        from .models import EditorDraftRevision
        draft = self.draft(); path = self.base+f'drafts/{draft["id"]}/'
        original = QuerySet.update
        def locked(query, **values):
            if query.model is EditorDraft and 'revision' in values:
                cause = sqlite3.OperationalError('database is locked')
                cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise OperationalError('database is locked') from cause
            return original(query, **values)
        other = copy.deepcopy(draft['payload']); other['document']['body'] = 'Newer human wording'
        def intervening(_delay):
            original(EditorDraft.objects.filter(pk=draft['id']), revision=2, payload=other)
            EditorDraftRevision.objects.create(draft_id=draft['id'], revision=2, payload=other,
                actor={'kind':'human'}, request_id=str(uuid4()), request_hash='other-save')
        with patch.object(QuerySet, 'update', locked), patch('workspace.chat.time.sleep', side_effect=intervening):
            self.send(path, {'expected_revision': 1, 'payload': draft['payload']}, method='patch', status=409)
        row = EditorDraft.objects.get(pk=draft['id'])
        self.assertEqual(row.revision, 2)
        self.assertEqual(row.payload, other)
        self.assertEqual(row.versions.count(), 2)

    def test_recent_drafts_are_distinct_newest_first_not_limited_to_twenty_jobs(self):
        chat = self.initialized()
        rows = [self.create() for _ in range(4)]
        for i, row in enumerate(rows):
            from .models import StagingProposal
            StagingProposal.objects.filter(pk=row['id']).update(title=f'Draft {i+1}')
            job = self.ask(chat, context={'proposal_id': row['id']})
            ChatJob.objects.filter(pk=job['id']).update(status='completed')
        for _ in range(22):
            job = self.ask(chat, context={'proposal_id': rows[1]['id']})
            ChatJob.objects.filter(pk=job['id']).update(status='completed')
        url = self.base+f'chat/{chat["id"]}/'
        recent = self.client.get(url).json()['recent_drafts']
        self.assertEqual([item['id'] for item in recent], [rows[1]['id'],rows[3]['id'],rows[2]['id']])
        self.assertEqual(recent[0]['title'], 'Draft 2')
        before = self.archive.head()['id']
        response = self.client.delete(self.url+rows[1]['id']+'/', {'expected_revision':1,'confirmed':True},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 204, response.content)
        self.assertEqual([item['id'] for item in self.client.get(url).json()['recent_drafts']],
            [rows[3]['id'], rows[2]['id'], rows[0]['id']])
        self.assertEqual(self.archive.head()['id'], before)

    def test_draft_deletion_blocks_active_chat_requests(self):
        from .models import StagingProposal
        chat = self.initialized(); row = self.create()
        job = self.ask(chat, context={'proposal_id':row['id']})
        path = self.url+row['id']+'/'
        data = {'expected_revision':row['revision'],'confirmed':True}
        result = self.client.delete(path, data, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code,409,result.content)
        self.assertNotEqual(StagingProposal.objects.get(pk=row['id']).status,'deleted')
        ChatJob.objects.filter(pk=job['id']).update(status='cancelled')
        result = self.client.delete(path,data,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code,204,result.content)
        denied = self.client.post(self.base+f'chat/{chat["id"]}/messages/', {'body':'Use deleted draft',
            'context':{'proposal_id':row['id']}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(denied.status_code,404,denied.content)
