"""Room privacy, independent requests, durable migration and attachment boundaries."""
import base64
import hashlib
import importlib
import io
from types import SimpleNamespace
from uuid import uuid4

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from .auth import issue_agent
from .models import (GeneralRoom, Membership, RoomMember, RoomMessage, RoomMention,
                     RoomAttachment, RoomAccessRequest, RoomThread, RoomThreadView)
from .test_staging import StagingTestBase


class RoomChatTests(StagingTestBase):
    def setUp(self):
        super().setUp()
        self.base=f'/api/papers/{self.pid}/rooms/'
        self.bob_client=APIClient();self.bob_client.force_login(self.bob)
        self.writer,token=issue_agent(self.alice,'Alice scientist',[self.pid])
        self.writer_client=APIClient();self.writer_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.room=self.write('',{'title':'Methods','description':'Compare fitting methods.'},self.other)
        self.path=self.room['id']+'/'
        self.write(self.path+'members/',{'agent_id':str(self.writer.pk)},status=200)

    def write(self,path,body,client=None,status=201,key=None,method='post'):
        result=getattr(client or self.other,method)(self.base+path,body,format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(result.status_code,status,result.content)
        return result.json()

    def read(self,path='',client=None,status=200):
        result=(client or self.other).get(self.base+path)
        self.assertEqual(result.status_code,status,result.content)
        return result.json()

    def inbox(self,client=None,query=''):
        result=(client or self.other).get(f'/api/papers/{self.pid}/pending/'+query)
        self.assertEqual(result.status_code,200,result.content)
        return result.json()

    def add_bob(self):
        return self.write(self.path+'members/',{'user_id':str(self.bob.pk)},status=200)

    def message(self,body='A note',client=None,**extra):
        return self.write(self.path+'messages/',{'body':body,**extra},client)

    def upload(self,name='data.csv',content=b'x,y\n1,2\n',client=None,**extra):
        return self.write(self.path+'attachments/',{'name':name,'content_base64':base64.b64encode(content).decode(),**extra},client)

    def test_required_description_directory_and_root_cannot_bypass_private_reads(self):
        self.message('Private room content @alice')
        for body in ({'title':'No description'},{'title':'Blank','description':'  '}): self.write('',body,status=400)
        public=self.read(client=self.client)['items'][0]
        self.assertEqual(public['description'],'Compare fitting methods.')
        self.assertFalse(public['is_member']);self.assertEqual(public['unread_count'],0)
        self.assertEqual(public['attention_count'],0);self.assertEqual(public['latest_sequence'],0)
        for client in (self.client,self.bob_client,self.bot):
            for route in ('messages/','members/','attachments/'):
                self.read(self.path+route,client,status=404)
            self.write(self.path+'messages/',{'body':'Root bypass'},client,status=404)
        self.assertNotIn('Private room content',str(self.inbox(self.client,f'?user_id={self.alice.pk}')))
        self.assertEqual(self.inbox()['counts']['comment'],1)
        self.assertIn('Private room content',str(self.read(self.path+'messages/',self.writer_client)))
        self.write(self.path,{'description':'New purpose'},self.bob_client,status=404,method='patch')
        self.write(self.path,{'description':'Discuss fit validation'},status=200,method='patch')
        self.assertEqual(self.read(self.path,self.client)['description'],'Discuss fit validation')

    def test_any_member_invites_existing_collaborators_and_no_automatic_paper_join(self):
        self.add_bob()
        self.write(self.path+'members/',{'user_id':str(self.root.pk)},self.bob_client,status=200)
        outsider=get_user_model().objects.create_user('outsider')
        self.write(self.path+'members/',{'user_id':str(outsider.pk)},status=400)
        Membership.objects.create(paper_id=self.pid,user=outsider,role='reviewer')
        c=APIClient();c.force_login(outsider)
        self.assertFalse(self.read(self.path,c)['is_member'])
        self.read(self.path+'messages/',c,status=404)
        self.write(self.path+'members/',{'user_id':str(outsider.pk)},self.bob_client,status=200)
        self.message('Reviewers can discuss',c)
        self.assertEqual(self.read(self.path)['member_count'],4)

    def test_request_visible_to_all_pending_and_member_approval_removes_for_all(self):
        before=self.archive.export();key=str(uuid4())
        row=self.write(self.path+'access-requests/',{'note':'I can help'},self.bob_client,key=key)
        self.assertEqual(self.write(self.path+'access-requests/',{'note':'I can help'},self.bob_client,key=key),row)
        again=self.write(self.path+'access-requests/',{'note':'Try again'},self.bob_client)
        self.assertEqual(again['id'],row['id']);self.assertEqual(RoomAccessRequest.objects.count(),1)
        for c in (self.client,self.other,self.bob_client,self.writer_client):
            self.assertEqual(self.inbox(c,'?kind=room_access')['total'],1)
            self.assertEqual(len(self.read(self.path+'access-requests/',c)['items']),1)
        target=self.path+'access-requests/'+row['id']+'/'
        self.write(target,{'action':'approve','expected_revision':1},self.client,status=403)
        self.write(target,{'action':'approve','expected_revision':1},self.bob_client,status=403)
        decision=str(uuid4());payload={'action':'approve','expected_revision':1}
        resolved=self.write(target,payload,status=200,key=decision)
        self.assertEqual(resolved['status'],'approved')
        self.assertEqual(self.write(target,payload,status=200,key=decision),resolved)
        self.write(target,payload,status=409)
        self.assertTrue(self.read(self.path,self.bob_client)['is_member'])
        for c in (self.client,self.other,self.bob_client):self.assertEqual(self.inbox(c)['counts']['room_access'],0)
        self.assertEqual(self.archive.export(),before)

    def test_decline_cancel_and_direct_invite_resolve_requests(self):
        for action,client in (('decline',self.other),('cancel',self.bob_client)):
            row=self.write(self.path+'access-requests/',{},self.bob_client)
            target=self.path+'access-requests/'+row['id']+'/'
            self.write(target,{'action':'cancel','expected_revision':1},self.other,status=403)
            self.write(target,{'action':action,'expected_revision':1},client,status=200)
            self.assertFalse(self.read(self.path,self.bob_client)['is_member'])
        row=self.write(self.path+'access-requests/',{},self.bob_client)
        self.add_bob()
        self.assertEqual(RoomAccessRequest.objects.get(pk=row['id']).status,'approved')
        self.write(self.path+'access-requests/',{},self.bob_client,status=400)

    def test_messages_replies_retry_and_read_marker_do_not_change_content(self):
        self.add_bob();before=self.archive.export();key=str(uuid4());data={'body':'Original'}
        first=self.write(self.path+'messages/',data,key=key)
        self.assertEqual(self.write(self.path+'messages/',data,key=key),first)
        self.write(self.path+'messages/',{'body':'Other'},key=key,status=409)
        second=self.message('Reply at bottom',self.bob_client,reply_to=first['id'])
        page=self.read(self.path+'messages/')
        self.assertEqual([m['sequence'] for m in page['items']],[1,2])
        self.assertEqual(second['reply_to']['id'],first['id'])
        other=self.write('',{'title':'Other','description':'Other purpose'})
        self.write(other['id']+'/messages/',{'body':'Cross room','reply_to':first['id']},status=404)
        for c in (self.client,self.other,self.bob_client):self.assertEqual(self.inbox(c)['counts']['comment'],0)
        self.assertEqual(self.read(self.path)['unread_count'],2)
        self.write(self.path+'read/',{'sequence':2},status=200)
        self.write(self.path+'read/',{'sequence':1},status=200)
        self.assertEqual(self.read(self.path)['last_read_sequence'],2)
        self.write(self.path+'read/',{'sequence':3},status=400)
        self.write(self.path+'read/',{'sequence':2},self.writer_client,status=403)
        self.assertEqual(self.read(self.path,self.bob_client)['unread_count'],2)
        self.assertEqual(self.archive.export(),before)

    def test_multiple_mentions_are_independent_and_handles_ignore_email(self):
        self.add_bob();roster=self.read(self.path+'members/')['mentions']
        handle=next(m['handle'] for m in roster if m['id']==f'agent:{self.writer.pk}')
        row=self.message(f'@alice. Please review, @bob and @{handle}',self.bob_client)
        self.assertEqual(len(row['mentions']),3)
        self.assertEqual(self.inbox()['counts']['comment'],1)
        self.assertEqual(self.inbox(self.bob_client)['counts']['comment'],1)
        self.assertEqual(self.inbox()['counts']['general_comment'],0)
        self.message('Email contact@alice.test and unknown @somebody',self.bob_client)
        self.assertEqual(self.inbox()['counts']['comment'],1)
        target=self.path+'messages/'+row['id']+'/mentions/'
        data={'recipient_id':f'human:{self.alice.pk}','resolved':True,'expected_revision':1}
        self.write(target,data,status=200)
        self.assertEqual(self.inbox()['counts']['comment'],1) # Agent remains independently pending.
        self.write(target,data,status=409)
        self.write(target,{'recipient_id':f'agent:{self.writer.pk}','resolved':True,'expected_revision':1},self.writer_client,status=200)
        self.assertEqual(self.inbox()['counts']['comment'],0)
        self.assertEqual(self.inbox(self.bob_client)['counts']['comment'],1)
        self.write(target,{**data,'resolved':False,'expected_revision':2},status=200)
        self.assertEqual(self.inbox()['counts']['comment'],1)
        self.assertTrue(self.inbox()['items'][0]['tagged_user'])
        self.write(self.path+'messages/',{'body':'Unknown','mentions':[f'human:{self.root.pk}']},status=400)

    def test_mention_permissions_and_agent_revocation(self):
        self.add_bob();self.write(self.path+'members/',{'user_id':str(self.root.pk)},status=200)
        row=self.message('@alice',self.bob_client);target=self.path+'messages/'+row['id']+'/mentions/'
        self.write(target,{'recipient_id':f'human:{self.alice.pk}','resolved':True,'expected_revision':1},self.client,status=403)
        self.writer.permissions={'comments':'disabled'};self.writer.save()
        self.read(self.path+'messages/',self.writer_client,status=403)
        self.assertEqual(self.inbox(self.writer_client)['counts']['comment'],0)
        self.writer.permissions={};self.writer.paper_ids=[];self.writer.save()
        self.read(self.path+'messages/',self.writer_client,status=404)
        self.write(self.path+'messages/',{'body':'Not member'},self.bot,status=404)
        self.write(self.path+'members/',{'agent_id':str(self.agent.pk)},status=200)
        self.write(self.path+'messages/',{'body':'Explicit agent member'},self.bot,status=201)

    def test_pagination_around_and_old_tagged_requests(self):
        root=self.message('@alice request')
        RoomMessage.objects.bulk_create([RoomMessage(room_id=self.room['id'],sequence=i,body=f'Message {i}',actor={}) for i in range(2,107)])
        latest=self.read(self.path+'messages/');self.assertEqual(latest['items'][0]['sequence'],57)
        self.assertTrue(latest['has_before']);self.assertFalse(latest['has_after'])
        previous=self.read(self.path+'messages/?before=57');self.assertEqual(previous['items'][0]['sequence'],7)
        older=self.read(self.path+'messages/?before=7');self.assertEqual(len(older['items']),6)
        self.assertFalse(older['has_before']);self.assertTrue(older['has_after'])
        self.assertEqual(self.read(self.path+'messages/?after=100')['items'][-1]['sequence'],106)
        around=self.read(self.path+'messages/?around='+root['id']);self.assertEqual(around['items'][0]['id'],root['id'])
        tagged=self.read(self.path+'messages/?tagged=1');self.assertEqual([m['id'] for m in tagged['items']],[root['id']])
        for query in ('before=-1','before=x','before=2&after=3','tagged=bad','around='+str(uuid4())):
            self.read(self.path+'messages/?'+query,status=404 if query.startswith('around') else 400)

    def test_attachment_private_unsent_binding_integrity_and_idempotent_delete(self):
        self.add_bob();file=self.upload();path=self.path+'attachments/'+file['id']+'/'
        self.read(path,self.bob_client,status=404);self.read(path,self.client,status=404)
        self.write(self.path+'messages/',{'attachment_ids':[file['id']]},self.bob_client,status=400)
        msg=self.message('',attachment_ids=[file['id']]);self.assertEqual(len(msg['attachments']),1)
        response=self.bob_client.get(self.base+path)
        self.assertEqual(response.content,b'x,y\n1,2\n');self.assertIn('no-store',response['Cache-Control'])
        self.assertEqual(response['X-Content-Type-Options'],'nosniff');self.assertIn('attachment',response['Content-Disposition'])
        self.write(path,{},status=403,method='delete')
        self.write(self.path+'messages/',{'attachment_ids':[file['id']]},status=400)
        other=self.upload('source.tex',b'\\section{Methods}')
        key=str(uuid4());delete=self.path+'attachments/'+other['id']+'/'
        self.write(delete,{},status=200,key=key,method='delete')
        self.write(delete,{},status=200,key=key,method='delete')
        RoomAttachment.objects.filter(pk=file['id']).update(content=b'Corrupted')
        self.read(path,status=400)

    def test_attachment_validations_and_limits(self):
        cases=[('../data.txt',b'x'),('code.py',b'print(1)'),('bad.csv',b'\xff'),('null.txt',b'a\0'),('bad.pdf',b'%PDF-1.7'),('bad.png',b'x'),('empty.txt',b'')]
        for name,content in cases:
            self.write(self.path+'attachments/',{'name':name,'content_base64':base64.b64encode(content).decode()},status=400)
        self.write(self.path+'attachments/',{'name':'big.txt','content_base64':base64.b64encode(b'x'*(10*1024*1024+1)).decode()},status=400)
        self.write(self.path+'attachments/',{'name':'x.txt','content_base64':'bad'},status=400)
        self.write(self.path+'attachments/',{'name':'x.txt','content_base64':'eA==','sha256':'0'*64},status=400)
        from PIL import Image
        data=io.BytesIO();Image.new('RGB',(2,2)).save(data,format='PNG')
        pic=self.upload('plot.png',data.getvalue());self.message('',attachment_ids=[pic['id']])
        image=self.other.get(self.base+self.path+'attachments/'+pic['id']+'/?inline=1')
        self.assertEqual(image.status_code,200);self.assertIn('inline',image['Content-Disposition'])
        pdf=self.upload('paper.pdf',b'%PDF-1.7\n%%EOF');self.message('',attachment_ids=[pdf['id']])
        result=self.other.get(self.base+self.path+'attachments/'+pdf['id']+'/?inline=1')
        self.assertIn('attachment',result['Content-Disposition'])

    def test_csrf_and_paper_isolation_apply_to_all_new_routes(self):
        csrf=APIClient(enforce_csrf_checks=True);csrf.force_login(self.alice)
        self.write(self.path+'messages/',{'body':'Fail'},csrf,status=403)
        stranger=APIClient();self.read(self.path,stranger,status=401)
        other_pid=str(uuid4());self.seed_paper(self.root,other_pid,'Other')
        result=self.client.get(f'/api/papers/{other_pid}/rooms/{self.room["id"]}/')
        self.assertEqual(result.status_code,404)
        Membership.objects.filter(paper_id=self.pid,user=self.alice).delete()
        self.read(self.path+'messages/',status=404)
        self.read(self.path+'messages/',self.writer_client,status=404)

    def test_removing_paper_access_revokes_room_membership_and_pending_requests(self):
        from .account_control import remove_member
        self.add_bob();self.message('@bob private assignment')
        other=self.write('',{'title':'Second','description':'Another room'})
        row=self.write(other['id']+'/access-requests/',{},self.bob_client)
        remove_member(self.pid,'bob')
        self.assertFalse(RoomMember.objects.filter(user=self.bob).exists())
        self.assertEqual(RoomAccessRequest.objects.get(pk=row['id']).status,'cancelled')
        Membership.objects.create(paper_id=self.pid,user=self.bob,role='reviewer')
        self.read(self.path+'messages/',self.bob_client,status=404)
        self.assertEqual(self.inbox(self.bob_client)['counts']['comment'],0)
        self.add_bob();self.assertEqual(self.inbox(self.bob_client)['counts']['comment'],1)

    def test_waiting_write_and_receipt_retry_recheck_revoked_room_access(self):
        from unittest.mock import patch
        from .community import mutate
        key=str(uuid4());payload={'body':'Retained message'}
        self.write(self.path+'messages/',payload,key=key)
        def revoked(*args,**kwargs):
            RoomMember.objects.filter(room_id=self.room['id'],user=self.alice).delete()
            return mutate(*args,**kwargs)
        with patch('workspace.room_chat.community_mutate',side_effect=revoked):
            self.write(self.path+'messages/',payload,key=key,status=404)
        self.assertEqual(RoomMessage.objects.count(),1)
        RoomMember.objects.create(room_id=self.room['id'],user=self.alice)
        with patch('workspace.room_chat.community_mutate',side_effect=revoked):
            self.write(self.path+'messages/',{'body':'Queued before revocation'},status=404)
        self.assertEqual(RoomMessage.objects.count(),1)

    def test_legacy_migration_keeps_authors_dates_links_and_resolved_requests(self):
        # Invoke the data migration against its model contract; never reverse new chat data.
        old=GeneralRoom.objects.create(paper_id=self.pid,title='Historical methods',actor={})
        stamp='2026-12-01T12:00:00Z'
        comment={'id':str(uuid4()),'body':'Original body','actor':{'kind':'human','label':'Bob'},'created_at':stamp,
                 'recipient':{'kind':'user','id':f'human:{self.alice.pk}','label':'Alice'}}
        reply={**comment,'id':str(uuid4()),'body':'Historical reply','created_at':'2026-12-01T12:01:00Z'}
        thread=RoomThread.objects.create(room=old,comments=[comment,reply],resolved=True)
        RoomThreadView.objects.create(thread=thread,user=self.alice,expanded=True)
        original=RoomThread.objects.values().get(pk=thread.pk)
        migrate=importlib.import_module('workspace.migrations.0023_import_room_messages').migrate_messages
        # The fixture created a new room earlier; no legacy comments there to copy.
        migrate(apps,SimpleNamespace(connection=connection))
        path=str(old.pk)+'/'
        messages=self.read(path+'messages/')['items']
        self.assertEqual([m['body'] for m in messages],['Original body','Historical reply'])
        self.assertEqual(messages[0]['actor'],comment['actor'])
        self.assertTrue(messages[0]['mentions'][0]['resolved'])
        self.assertEqual(messages[1]['reply_to']['id'],messages[0]['id'])
        self.assertEqual(RoomThread.objects.values().get(pk=thread.pk),original)
        self.assertEqual(self.read(path+'legacy-location/?thread_id='+str(thread.pk)+'&comment_id='+reply['id'])['message_id'],messages[1]['id'])
        self.assertEqual(self.read(path,self.client)['member_count'],3)
        self.assertEqual(self.read(path)['description'],'Discussion about Historical methods.')
        self.assertEqual(self.inbox()['counts']['comment'],0)
        from django.db.migrations.exceptions import IrreversibleError
        with self.assertRaises(IrreversibleError):
            importlib.import_module('workspace.migrations.0023_import_room_messages').reverse_if_empty(apps,SimpleNamespace(connection=connection))
        self.write(path+'threads/',{'body':'Old write'},status=410)
        RoomMember.objects.filter(room=old,user=self.root).delete()
        self.read(path+'threads/'+str(thread.pk)+'/',self.client,status=404)
        self.read(path+'legacy-location/?thread_id='+str(thread.pk),self.client,status=404)
