"""Presence, revocation and the shared worker/MCP request lifecycle."""
from datetime import timedelta
from uuid import uuid4
from django.utils import timezone
from rest_framework.test import APIClient
from .test_staging import StagingTestBase
from .auth import issue_agent
from .models import AgentInboxRequest, RoomMessage, RoomAgent, RoomMention, UserPresence, ChatJob


class AgentInboxTests(StagingTestBase):
    def test_worker_orders_private_chat_and_addressed_requests_without_starvation(self):
        self.prefs(auto_reply_rooms=True)
        self.message('Older addressed request')
        service, instance = self.register()
        self.send(self.base+'chat/', {'service_id': service, 'branch': 'master', 'title': 'New private work'}, self.other, 201)
        job = self.send(f'/api/chat/services/{service}/claim/', {'instance': instance})['job']
        self.assertEqual(job['kind'], 'inbox')
        self.assertEqual(job['body'], 'Older addressed request')

    def test_older_private_chat_initialization_keeps_its_place(self):
        self.prefs(auto_reply_rooms=True)
        service, instance = self.register()
        self.send(self.base+'chat/', {'service_id': service, 'branch': 'master', 'title': 'Older private work'}, self.other, 201)
        self.message('Newer addressed request')
        job = self.send(f'/api/chat/services/{service}/claim/', {'instance': instance})['job']
        self.assertEqual(job['kind'], 'initialize')
        self.assertIsNotNone(self.claim())  # The other eligible request is still available.

    def test_source_context_keeps_room_description_reply_and_attachment_metadata(self):
        import base64
        previous = self.send(self.path+'messages/', {'body': 'Earlier result'}, self.bob_client, 201)
        uploaded = self.send(self.path+'attachments/', {'name': 'measurements.csv',
            'content_base64': base64.b64encode(b'x,y\n1,2\n').decode()}, self.bob_client, 201)
        self.prefs(auto_reply_rooms=True)
        message = self.message('Inspect this table', reply_to=previous['id'], attachment_ids=[uploaded['id']])
        self.send(self.path+'messages/', {'body': 'Later clarification'}, self.bob_client, 201)
        context = self.claim()['context']
        self.assertEqual(context['room']['description'], 'Discuss results')
        self.assertEqual(context['source_message']['id'], message['id'])
        self.assertEqual(context['source_message']['reply_to']['id'], previous['id'])
        attachment = context['source_message']['attachments'][0]
        self.assertEqual(attachment['name'], 'measurements.csv')
        self.assertEqual(attachment['sha256'], uploaded['sha256'])
        self.assertIn('/attachments/', attachment['url'])
        self.assertNotIn('content_base64', attachment)
        self.assertTrue(context['conversation_history']['has_after'])
        self.assertTrue(context['conversation_history']['details_omitted'])
        self.assertIn('around='+message['id'], context['conversation_history']['read_path'])

    def test_long_room_history_is_explicitly_partial_with_cursors(self):
        from .models import GeneralRoom
        room = GeneralRoom.objects.get(pk=self.path.split('/')[-2])
        RoomMessage.objects.bulk_create([RoomMessage(room=room, sequence=n, body='Context',
            actor={'kind': 'human', 'id': 'human:'+str(self.bob.pk), 'owner_id': str(self.bob.pk), 'label': 'bob'})
            for n in range(1, 36)])
        self.prefs(auto_reply_rooms=True); self.message()
        context = self.claim()['context']
        self.assertEqual(len(context['conversation_messages']), 30)
        self.assertTrue(context['conversation_history']['has_before'])
        self.assertEqual(context['conversation_history']['last_sequence'], 36)

    def test_inbox_pages_do_not_hide_eligible_requests_after_first_fifty(self):
        self.prefs(auto_reply_rooms=True)
        message = self.message()
        original = AgentInboxRequest.objects.get()
        AgentInboxRequest.objects.bulk_create([AgentInboxRequest(agent=self.agent, paper_id=self.pid,
            room=original.room, message_id=message['id'], source_id='pagination-fixture:'+str(n),
            source=original.source, status='queued') for n in range(51)])
        page = self.bot.get('/api/agent-inbox/').json()
        self.assertEqual(len(page['items']), 50); self.assertEqual(page['next_offset'], 50)
        self.assertEqual(page['poll_after_seconds'], 60)
        self.assertEqual(page['reply_preferences'], {'rooms': True, 'comments': False})
        second = self.bot.get('/api/agent-inbox/?offset=50&paper_id='+self.pid).json()
        self.assertEqual(len(second['items']), 2); self.assertIsNone(second['next_offset'])
        self.assertTrue({x['id'] for x in page['items']}.isdisjoint(x['id'] for x in second['items']))
        for value in ('bad', '-1', '100001'):
            self.assertEqual(self.bot.get('/api/agent-inbox/?offset='+value).status_code, 400)

    def test_worker_claims_enabled_comment_and_supplies_complete_thread_location(self):
        self.prefs(auto_reply_comments=True)
        self.send(self.base+'discussions/', {'branch': 'master', 'commit_id': self.first['id'], 'command': {
            'type': 'comment', 'body': 'Review the source', 'target': {'kind': 'paper', 'id': 'paper'},
            'recipient': {'kind': 'agent', 'id': 'agent:'+str(self.agent.pk)}}}, self.other)
        service, instance = self.register()
        job = self.send(f'/api/chat/services/{service}/claim/', {'instance': instance})['job']
        self.assertEqual(job['kind'], 'inbox')
        self.assertEqual(job['context']['thread']['target']['kind'], 'paper')
        self.assertEqual(job['context']['thread']['target']['id'], 'paper')
        self.assertIn('/discussions/?branch=master&commit=', job['context']['conversation_history']['read_path'])
        self.assertFalse(job['context']['conversation_history']['details_omitted'])
        self.assertIsNone(self.claim())  # The dedicated worker already owns this request.

    def setUp(self):
        super().setUp()
        self.agent,token=issue_agent(self.alice,'sqr_chat',[self.pid])
        self.bot=APIClient();self.bot.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.bob_client=APIClient();self.bob_client.force_login(self.bob)
        self.base=f'/api/papers/{self.pid}/'
        room=self.send(self.base+'rooms/',{'title':'Lab','description':'Discuss results'},self.other,201)
        self.path=self.base+'rooms/'+room['id']+'/'
        self.send(self.path+'members/',{'agent_id':str(self.agent.pk)},self.other)
        self.send(self.path+'members/',{'user_id':str(self.bob.pk)},self.other)

    def send(self,path,body,client=None,status=200,method='post',key=None):
        result=getattr(client or self.bot,method)(path,body,format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(result.status_code,status,result.content)
        return result.json()

    def prefs(self,**values):
        return self.send(f'/api/agents/{self.agent.pk}/reply-preferences/',values,self.other,method='patch')

    def message(self,body='Please explain this result',client=None,**extra):
        return self.send(self.path+'messages/',{'body':body,'mentions':['agent:'+str(self.agent.pk)],**extra},client or self.bob_client,201)

    def claim(self,key=None):
        return self.send('/api/agent-inbox/',{'action':'claim'},key=key)['request']

    def finish(self,row,body='Here is the answer',status=200):
        return self.send('/api/agent-inbox/',{'action':'complete','id':row['id'],'claim':row['claim'],'body':body},status=status)

    def register(self):
        service=str(uuid4());instance=str(uuid4())
        self.send('/api/chat/services/',{'id':service,'instance':instance,'provider':'codex','label':'Synthetic worker',
            'machine':'test','working_directory':'/tmp','runtime_ready':True},status=201)
        return service,instance

    def test_disabled_default_owner_preferences_idempotent_reply_and_no_resolution(self):
        original=self.archive.export();message=self.message()
        self.assertEqual(message['agent_requests'][0]['status'],'disabled');self.assertIsNone(self.claim())
        self.send(f'/api/agents/{self.agent.pk}/reply-preferences/',{'auto_reply_rooms':True},self.client,404,method='patch')
        self.send(f'/api/agents/{self.agent.pk}/reply-preferences/',{'auto_reply_rooms':True},status=403,method='patch')
        self.prefs(auto_reply_rooms=True);key=str(uuid4());row=self.claim(key)
        self.assertEqual(self.claim(key)['id'],row['id']);self.assertIsNone(self.claim())
        done=self.finish(row);self.assertEqual(done['status'],'replied')
        self.assertEqual(self.finish(row)['response_id'],done['response_id']);self.finish(row,'Changed answer',409)
        self.assertEqual(RoomMessage.objects.count(),2);self.assertFalse(RoomMention.objects.get(message_id=message['id']).resolved)
        self.assertEqual(self.archive.export(),original)

    def test_no_agent_reply_loop_and_human_direct_reply_triggers(self):
        self.prefs(auto_reply_rooms=True);self.message('Agent to itself',self.bot);self.assertIsNone(self.claim())
        authored=RoomMessage.objects.last()
        self.send(self.path+'messages/',{'body':'Human follow-up','reply_to':str(authored.pk)},self.other,201)
        self.assertIsNotNone(self.claim());self.assertEqual(AgentInboxRequest.objects.count(),1)

    def test_comment_preference_and_original_thread_reply(self):
        self.prefs(auto_reply_rooms=True)
        self.send(self.base+'discussions/',{'branch':'master','commit_id':self.first['id'],'command':{
            'type':'comment','body':'Check the manuscript','target':{'kind':'paper','id':'paper'},
            'recipient':{'kind':'agent','id':'agent:'+str(self.agent.pk)}}},self.other)
        self.assertIsNone(self.claim());self.prefs(auto_reply_comments=True)
        row=self.claim();self.assertIn('thread_id',row['context']['source']);self.finish(row)
        threads=self.other.get(self.base+'discussions/').json()['threads']
        self.assertEqual(len(threads),1);thread=next(iter(threads.values()))
        self.assertEqual(len(thread['comments']),2);self.assertFalse(thread['resolved'])
        self.assertEqual(thread['comments'][-1]['recipient']['id'],'human:'+str(self.alice.pk))
        self.assertEqual(self.bob_client.get(self.base+'pending/?kind=general_comment').json()['total'],0)
        self.assertEqual(thread['comments'][0]['agent_requests'][0]['status'],'replied')

    def test_remove_agent_or_owner_revokes_access_but_retains_history(self):
        self.prefs(auto_reply_rooms=True);self.message();row=self.claim()
        self.send(self.path+'members/remove/',{'user_id':str(self.alice.pk),'confirmed':True},self.bob_client,403)
        self.send(self.path+'members/remove/',{'agent_id':str(self.agent.pk),'confirmed':True},self.client,404)
        self.send(self.path+'members/remove/',{'agent_id':str(self.agent.pk),'confirmed':True},self.other)
        self.assertEqual(self.bot.get(self.path+'messages/').status_code,404)
        self.assertFalse(self.bot.get(self.path).json()['is_member']);self.assertEqual(self.bot.get(self.path).json()['latest_sequence'],0)
        self.assertEqual(self.bot.get('/api/agent-inbox/').json()['items'],[]);self.finish(row,status=409)
        self.assertEqual(RoomMessage.objects.count(),1)
        self.send(self.path+'members/',{'agent_id':str(self.agent.pk)},self.other)
        self.send(self.path+'members/remove/',{'user_id':str(self.alice.pk),'confirmed':True},self.other)
        self.assertFalse(RoomAgent.objects.filter(agent=self.agent).exists());self.assertEqual(self.other.get(self.path+'messages/').status_code,404)
        self.assertEqual(self.bob_client.get(self.path+'messages/').status_code,200)
        self.send(self.path+'members/remove/',{'user_id':str(self.bob.pk),'confirmed':True},self.bob_client,400)

    def test_username_presence_expiry_and_roster(self):
        self.alice.first_name='Alice';self.alice.last_name='Morgan';self.alice.save()
        self.send('/api/presence/',{'active':True},self.other)
        def person(): return next(x for x in self.other.get(self.path+'members/').json()['items'] if x['username']=='alice')
        self.assertEqual(person()['name'],'alice');self.assertEqual(person()['presence']['status'],'online')
        self.assertEqual(self.other.get(self.path+'members/').json()['agents'][0]['label'],'sqr_chat (alice)')
        UserPresence.objects.filter(user=self.alice).update(last_active=timezone.now()-timedelta(minutes=5))
        self.assertEqual(person()['presence']['status'],'away')
        UserPresence.objects.filter(user=self.alice).update(last_seen=timezone.now()-timedelta(seconds=90))
        self.assertEqual(person()['presence']['status'],'offline');self.send('/api/presence/',{'active':True},status=403)

    def test_disable_and_resolution_stop_execution(self):
        self.prefs(auto_reply_rooms=True);self.message();row=self.claim()
        self.prefs(auto_reply_rooms=False);self.finish(row,status=409)
        self.prefs(auto_reply_rooms=True);message=self.message('Second request')
        self.send(self.path+f'messages/{message["id"]}/mentions/',{'recipient_id':'agent:'+str(self.agent.pk),
            'resolved':True,'expected_revision':1},self.other)
        self.assertIsNone(self.claim())

    def test_expired_claim_requires_owner_retry(self):
        self.prefs(auto_reply_rooms=True);self.message();row=self.claim()
        AgentInboxRequest.objects.filter(pk=row['id']).update(lease_until=timezone.now()-timedelta(seconds=1))
        self.assertIsNone(self.claim());self.finish(row,status=409)
        self.send('/api/agent-inbox/'+row['id']+'/',{'action':'retry','confirmed':True},self.bob_client,404)
        self.send('/api/agent-inbox/'+row['id']+'/',{'action':'retry','confirmed':True},self.other)
        fresh=self.claim();self.assertEqual(row['id'],fresh['id']);self.assertNotEqual(row['claim'],fresh['claim'])
        self.finish(row,status=409);self.finish(fresh)

    def test_worker_and_mcp_compete_and_worker_posts_once(self):
        self.prefs(auto_reply_rooms=True);self.message();service,instance=self.register()
        job=self.send(f'/api/chat/services/{service}/claim/',{'instance':instance})['job']
        self.assertEqual(job['kind'],'inbox');self.assertTrue(job['review_first']);self.assertIsNone(self.claim())
        self.assertEqual(self.other.get(self.base+'chat/').json()['items'],[])
        runtime=APIClient();runtime.credentials(HTTP_AUTHORIZATION='Bearer '+job['token'])
        self.assertEqual(runtime.get('/api/chat/context/').status_code,200)
        self.send(self.path+'messages/',{'body':'Duplicate'},runtime,403)
        base={'claim':job['claim'],'instance':instance,'event_id':str(uuid4())}
        self.send('/api/chat/jobs/'+job['id']+'/',{**base,'action':'session','session_id':'isolated-session'})
        event={**base,'event_id':str(uuid4()),'action':'complete','body':'Worker reply'}
        self.send('/api/chat/jobs/'+job['id']+'/',event);self.send('/api/chat/jobs/'+job['id']+'/',event)
        self.assertEqual(AgentInboxRequest.objects.get().status,'replied');self.assertEqual(RoomMessage.objects.count(),2)
        self.assertFalse(RoomMention.objects.get().resolved)

    def test_removed_agent_runtime_token_stops_work(self):
        self.prefs(auto_reply_rooms=True);self.message();service,instance=self.register()
        job=self.send(f'/api/chat/services/{service}/claim/',{'instance':instance})['job']
        runtime=APIClient();runtime.credentials(HTTP_AUTHORIZATION='Bearer '+job['token'])
        self.send(self.path+'members/remove/',{'agent_id':str(self.agent.pk),'confirmed':True},self.other)
        self.assertEqual(runtime.get('/api/chat/context/').status_code,401)
        self.assertEqual(ChatJob.objects.get(pk=job['id']).status,'cancelled')

    def test_new_agents_require_explicit_membership(self):
        other,token=issue_agent(self.alice,'new',[self.pid]);client=APIClient();client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(client.get(self.path+'messages/').status_code,404)
        self.send(self.path+'members/',{'agent_id':str(other.pk)},self.other)
        self.assertEqual(client.get(self.path+'messages/').status_code,200)


    def test_worker_stages_on_own_branch_and_cannot_publish_without_review(self):
        self.prefs(auto_reply_rooms=True);self.message();service,instance=self.register()
        job=self.send(f'/api/chat/services/{service}/claim/',{'instance':instance})['job']
        runtime=APIClient();runtime.credentials(HTTP_AUTHORIZATION='Bearer '+job['token'])
        fork=self.send(self.base+'branches/',{'name':'alice/inbox-work','from_branch':'master',
            'base_commit':self.first['id'],'expected_head':self.first['id'],'note':'Review branch'},runtime,201)
        proposal=self.send(self.base+'staging/',{'title':'Requested correction','branch':'alice/inbox-work',
            'expected_head':fork['id'],'review_first':True},runtime,201)
        self.send(self.base+'staging/'+proposal['id']+'/',{'action':'publish','confirmed':True,
            'expected_revision':proposal['revision'],'expected_head':fork['id'],'note':'Not approved'},runtime,403)
        self.assertEqual(self.archive.head()['id'],self.first['id'])
        self.assertEqual(self.archive.head('alice/inbox-work')['id'],fork['id'])
        self.assertEqual(ChatJob.objects.get(pk=job['id']).proposal_id.__str__(),proposal['id'])

    def test_inbox_is_exact_agent_private_and_checks_current_comment_grants(self):
        self.prefs(auto_reply_rooms=True);self.message()
        sibling,token=issue_agent(self.alice,'sibling',[self.pid]);client=APIClient();client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(client.get('/api/agent-inbox/').json()['items'],[])
        self.assertEqual(self.other.get('/api/agent-inbox/').status_code,403)
        row=self.claim();self.agent.permissions={'comments':'disabled'};self.agent.save(update_fields=['permissions'])
        self.finish(row,status=403)
        self.assertEqual(RoomMessage.objects.count(),1)


    def test_resolved_old_requests_do_not_starve_new_work(self):
        self.prefs(auto_reply_rooms=True);old=self.message('Old addressed request')
        source=AgentInboxRequest.objects.get();RoomMention.objects.filter(message_id=old['id']).update(resolved=True)
        AgentInboxRequest.objects.bulk_create([AgentInboxRequest(agent=self.agent,paper_id=self.pid,room=source.room,
            message=source.message,source_id='old:'+str(i),source=source.source) for i in range(105)])
        fresh=self.message('New request');available=self.bot.get('/api/agent-inbox/').json()['items']
        self.assertEqual(len(available),1);self.assertEqual(self.claim()['context']['source']['message_id'],fresh['id'])

    def test_empty_worker_response_becomes_visible_failure_without_a_reply(self):
        self.prefs(auto_reply_rooms=True);self.message();service,instance=self.register()
        job=self.send(f'/api/chat/services/{service}/claim/',{'instance':instance})['job']
        base={'claim':job['claim'],'instance':instance,'event_id':str(uuid4())}
        self.send('/api/chat/jobs/'+job['id']+'/',{**base,'action':'session','session_id':'empty-response-session'})
        self.send('/api/chat/jobs/'+job['id']+'/',{**base,'event_id':str(uuid4()),'action':'complete','body':''})
        self.assertEqual(AgentInboxRequest.objects.get().status,'failed');self.assertEqual(RoomMessage.objects.count(),1)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings
from django.contrib.auth import get_user_model
from .tests import RuntimeMixin
from .models import GeneralRoom, RoomMember


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InboxConcurrencyTests(RuntimeMixin, TransactionTestCase):
    def test_competing_claims_take_one_request_only(self):
        user=get_user_model().objects.create_superuser('root');pid=str(uuid4());self.seed_paper(user,pid,'Fixture')
        agent,_=issue_agent(user,'worker',[pid]);agent.auto_reply_rooms=True;agent.save()
        room=GeneralRoom.objects.create(paper_id=pid,title='Lab',description='Test',actor={})
        RoomMember.objects.create(room=room,user=user);RoomAgent.objects.create(room=room,agent=agent)
        message=RoomMessage.objects.create(room=room,sequence=1,body='Request',actor={'kind':'human'})
        row=AgentInboxRequest.objects.create(agent=agent,paper_id=pid,room=room,message=message,source_id='room:'+str(message.pk),
            source={'body':'Request','branch':'master','room_id':str(room.pk),'message_id':str(message.pk)})
        barrier=Barrier(2)
        def run():
            close_old_connections()
            try:
                client=APIClient();client.force_authenticate(user=user,token=agent);barrier.wait(timeout=10)
                result=client.post('/api/agent-inbox/',{'action':'claim'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
                return result.status_code,result.json()
            finally: close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:run(),range(2)))
        self.assertEqual([r[0] for r in results],[200,200],results)
        claimed=[r[1]['request'] for r in results if r[1]['request']]
        self.assertEqual(len(claimed),1);self.assertEqual(claimed[0]['id'],str(row.pk))
