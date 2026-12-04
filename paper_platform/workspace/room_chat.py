"""Private room messages behind a paper-visible room directory and access requests."""
import base64
import binascii
import hashlib
import io
import re
from pathlib import PurePath

from django.db.models import Max
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied

from .archive import ArchiveError, Conflict, text_value, uid
from .auth import unexpired_tokens
from .agent_permissions import require, active_chain
from .community import fields, mutate as community_mutate, optional_text, response
from .models import (Agent, GeneralRoom, Membership, RoomMember, RoomAgent, RoomMessage, RoomMention,
                     RoomAttachment, RoomAccessRequest)
from .room_presence import has_room_access, display_actor, human_status, agent_status
from .recipients import recipient_identities
from .views import access, human_only

MAX_ATTACHMENT = 10 * 1024 * 1024
MAX_ATTACHMENTS = 5


def enter(request, paper_id, room_id=None, *, member=True):
    archive = access(request, paper_id)
    require(request, 'comments')
    if room_id is None:
        return archive, None
    room = GeneralRoom.objects.filter(pk=room_id, paper_id=paper_id).first()
    if room is None or (member and not has_room_access(room, request.user, request.auth)):
        raise NotFound('Room not found or membership is required.')
    return archive, room


def mutate(request, archive, action, callback):
    # Recheck membership after waiting for the write lock, including receipt replay.
    # A request queued before access revocation must not disclose or append private data.
    room_id=request.parser_context.get('kwargs',{}).get('room_id')
    public=action.split(':')[0] in ('chat_access_request','chat_access_decision')
    return community_mutate(request,archive,action,callback,
        authorize=lambda: enter(request,archive.paper_id,room_id,member=not public))


def valid_users(paper_id):
    return Membership.objects.filter(paper_id=paper_id, user__is_active=True).select_related('user')


def user_key(value):
    if not isinstance(value, (str, int)) or not str(value).isdigit() or len(str(value)) > 18:
        raise ArchiveError('Select a paper collaborator by user_id.')
    return int(value)


def add_member(room, user_id, actor):
    row = valid_users(room.paper_id).select_for_update().filter(user_id=user_key(user_id)).first()
    if row is None:
        raise ArchiveError('Only current paper collaborators can join this room.')
    RoomMember.objects.get_or_create(room=room, user_id=row.user_id, defaults={'actor': actor})
    for pending in RoomAccessRequest.objects.select_for_update().filter(room=room, requester_id=row.user_id, status='pending'):
        pending.status='approved'; pending.revision+=1; pending.decided_by=actor
        pending.save(update_fields=['status','revision','decided_by','updated_at'])


def room_data(room, user, agent=None):
    member = RoomMember.objects.filter(room=room, user=user).first() if has_room_access(room,user,agent) else None
    latest = room.messages.aggregate(n=Max('sequence'))['n'] or 0 if member else 0
    pending = room.access_requests.filter(requester=user, status='pending').first()
    return {'id':str(room.pk), 'paper_id':str(room.paper_id), 'title':room.title,
            'description':room.description, 'actor':room.actor, 'created_at':room.created_at.isoformat(),
            'is_member':bool(member), 'member_count':room.members.filter(user_id__in=valid_users(room.paper_id).values('user_id')).count(),
            'agent_count':room.agent_members.filter(agent__active=True,agent__owner_id__in=room.members.values('user_id')).count(),
            'unread_count':room.messages.filter(sequence__gt=member.last_read_sequence).count() if member else 0,
            'latest_sequence':latest, 'last_read_sequence':member.last_read_sequence if member else 0,
            'attention_count':RoomMention.objects.filter(message__room=room,recipient_id__in=recipient_identities(user),resolved=False).values('message_id').distinct().count() if member else 0,
            'access_request':request_data(pending,user) if pending else None}


def request_data(row, user):
    member=RoomMember.objects.filter(room=row.room,user=user).exists()
    return {'id':str(row.pk),'room_id':str(row.room_id),'room_title':row.room.title,
            'requester_id':str(row.requester_id),'requester_username':row.requester.username,
            'note':row.note,'status':row.status,'revision':row.revision,'actor':row.actor,
            'decided_by':row.decided_by,'created_at':row.created_at.isoformat(),
            'can_decide':member and row.status=='pending',
            'can_cancel':row.requester_id==user.pk and row.status=='pending'}


@api_view(['GET','POST'])
def rooms(request,paper_id):
    archive,_=enter(request,paper_id)
    if request.method=='GET':
        try: offset=int(request.query_params.get('offset','0'))
        except ValueError: raise ArchiveError('Invalid room offset.')
        if offset<0: raise ArchiveError('Invalid room offset.')
        rows=GeneralRoom.objects.filter(paper_id=paper_id).order_by('created_at','id')
        selected=list(rows[offset:offset+51])
        return response({'items':[room_data(r,request.user,request.auth) for r in selected[:50]],
                         'next_offset':offset+50 if len(selected)>50 else None})
    fields(request.data,('title','description','member_ids'))
    title=text_value(request.data.get('title'),120)
    description=text_value(request.data.get('description'),3000)
    invited=request.data.get('member_ids',[])
    if not isinstance(invited,list) or len(invited)>100: raise ArchiveError('Select up to100 paper collaborators.')
    def create(actor):
        row=GeneralRoom.objects.create(paper_id=paper_id,title=title,description=description,actor=actor)
        add_member(row,request.user.pk,actor)
        for user_id in invited: add_member(row,user_id,actor)
        if isinstance(request.auth, Agent): RoomAgent.objects.create(room=row, agent=request.auth)
        return room_data(row,request.user,request.auth)
    return response(mutate(request,archive,'chat_room_create',create),201)


@api_view(['GET','PATCH'])
def room_detail(request,paper_id,room_id):
    archive,room=enter(request,paper_id,room_id,member=request.method!='GET')
    if request.method=='GET': return response(room_data(room,request.user,request.auth))
    fields(request.data,('title','description'))
    def update(actor):
        row=GeneralRoom.objects.select_for_update().get(pk=room.pk)
        if 'title' in request.data: row.title=text_value(request.data['title'],120)
        if 'description' in request.data: row.description=text_value(request.data['description'],3000)
        row.save(update_fields=['title','description'])
        return room_data(row,request.user,request.auth)
    return response(mutate(request,archive,'chat_room_edit:'+str(room.pk),update))


def mention_candidates(room):
    users=list(valid_users(room.paper_id).filter(user_id__in=room.members.values('user_id')))
    result=[{'kind':'user','id':f'human:{row.user_id}','label':row.user.username,
             'username':row.user.username,'handle':row.user.username,'user_id':str(row.user_id)} for row in users]
    agents=Agent.objects.filter(unexpired_tokens(),owner_id__in=[row.user_id for row in users],active=True,
        pk__in=room.agent_members.values('agent_id')).select_related('owner')
    for agent in agents:
        if str(room.paper_id) not in agent.paper_ids or not active_chain(agent): continue
        result.append({'kind':'agent','id':f'agent:{agent.pk}','label':f'{agent.name} ({agent.owner.username})',
                       'name':agent.name,'owner_username':agent.owner.username,'user_id':str(agent.owner_id),
                       'handle':f'{agent.owner.username}/{slugify(agent.name)[:40] or "agent"}-{str(agent.pk)[:8]}'})
    return result


@api_view(['GET','POST'])
def members(request,paper_id,room_id):
    archive,room=enter(request,paper_id,room_id)
    if request.method=='POST':
        fields(request.data,('user_id','agent_id'))
        if bool(request.data.get('user_id'))==bool(request.data.get('agent_id')): raise ArchiveError('Select one person or agent.')
        def add(actor):
            GeneralRoom.objects.select_for_update().get(pk=room.pk)
            if request.data.get('agent_id'):
                agent=Agent.objects.select_related('owner').filter(pk=uid(request.data['agent_id']),active=True,
                    owner_id__in=room.members.values('user_id')).first()
                if not agent or not active_chain(agent) or str(paper_id) not in agent.paper_ids:
                    raise ArchiveError('Choose an active paper agent whose owner belongs to this room.')
                RoomAgent.objects.get_or_create(room=room,agent=agent)
            else:
                add_member(room,request.data.get('user_id'),actor)
            return {'added':True}
        mutate(request,archive,'chat_member_add:'+str(room.pk),add)
    members=list(valid_users(paper_id).filter(user_id__in=room.members.values('user_id')))
    candidates=valid_users(paper_id).exclude(user_id__in=[m.user_id for m in members])
    manager=room_manager(room)
    can_manage=not isinstance(request.auth,Agent) and (request.user.pk==manager or
        (request.user.username=='root' and request.user.is_superuser))
    render=lambda row:{'id':str(row.user_id),'username':row.user.username,'name':row.user.username,
        'presence':human_status(row.user),'can_remove':not isinstance(request.auth,Agent) and
        (can_manage or request.user.pk==row.user_id)}
    agents=[]; agent_candidates=[]
    joined=set(room.agent_members.values_list('agent_id',flat=True))
    for agent in Agent.objects.filter(active=True,owner_id__in=[m.user_id for m in members]).select_related('owner'):
        if not active_chain(agent) or str(paper_id) not in agent.paper_ids: continue
        item={'id':str(agent.pk),'name':agent.name,'label':f'{agent.name} ({agent.owner.username})',
              'owner_username':agent.owner.username,'presence':agent_status(agent),
              'can_remove':not isinstance(request.auth,Agent) and (can_manage or request.user.pk==agent.owner_id)}
        (agents if agent.pk in joined else agent_candidates).append(item)
    return response({'items':[render(row) for row in members], 'candidates':[render(row) for row in candidates],
                     'agents':agents,'agent_candidates':agent_candidates,'can_manage':can_manage,
                     'mentions':mention_candidates(room)})


def room_manager(room):
    creator=room.actor.get('owner_id')
    if creator and room.members.filter(user_id=creator).exists(): return int(creator)
    # A departing creator hands management to the longest-standing remaining member.
    return room.members.order_by('joined_at','pk').values_list('user_id',flat=True).first()


@api_view(['POST'])
def remove_member(request,paper_id,room_id):
    human_only(request)
    archive,room=enter(request,paper_id,room_id)
    fields(request.data,('user_id','agent_id','confirmed'))
    if request.data.get('confirmed') is not True: raise ArchiveError('Confirm removal from this room.')
    if bool(request.data.get('user_id'))==bool(request.data.get('agent_id')):
        raise ArchiveError('Select one person or agent.')
    def remove(actor):
        GeneralRoom.objects.select_for_update().get(pk=room.pk)
        manager=request.user.pk==room_manager(room) or (request.user.username=='root' and request.user.is_superuser)
        if request.data.get('agent_id'):
            agent=Agent.objects.filter(pk=uid(request.data['agent_id'])).first()
            if not agent or not (manager or agent.owner_id==request.user.pk):
                raise PermissionDenied('Only the room manager or agent owner may remove this agent.')
            RoomAgent.objects.filter(room=room,agent=agent).delete()
            agents=[agent.pk]
        else:
            user_id=user_key(request.data['user_id'])
            if not (manager or user_id==request.user.pk):
                raise PermissionDenied('Only the room manager may remove another person.')
            if room.members.filter(user_id=user_id).exists() and room.members.count()<=1:
                raise ArchiveError('Add another member before the last person leaves.')
            agents=list(Agent.objects.filter(owner_id=user_id).values_list('pk',flat=True))
            RoomAgent.objects.filter(room=room,agent_id__in=agents).delete()
            RoomMember.objects.filter(room=room,user_id=user_id).delete()
        from .agent_inbox import cancel_requests
        from .models import AgentInboxRequest
        cancel_requests(AgentInboxRequest.objects.filter(room=room,agent_id__in=agents), 'Room access removed.')
        return {'removed':True,'is_member':room.members.filter(user=request.user).exists()}
    return response(mutate(request,archive,'chat_member_remove:'+str(room.pk),remove))


def resolve_mentions(room,body,explicit):
    choices=mention_candidates(room); by_id={r['id']:r for r in choices}
    if explicit is None: explicit=[]
    if not isinstance(explicit,list) or len(explicit)>40 or any(not isinstance(k,str) for k in explicit):
        raise ArchiveError('mentions must contain up to40 recipient IDs from the room member list.')
    if any(k not in by_id for k in explicit): raise ArchiveError('Only room members and their authorized agents can be mentioned.')
    selected=set(explicit)
    # A known canonical handle is resolved to a stable ID; email addresses do not match.
    for row in choices:
        if re.search(r'(?<![\w@])@'+re.escape(row['handle'])+r'(?![\w@/-]|\.[\w])',body): selected.add(row['id'])
    if len(selected)>40: raise ArchiveError('Mention at most40 members in one message.')
    return [by_id[key] for key in sorted(selected)]


def attachment_data(row):
    return {'id':str(row.pk),'name':row.name,'media_type':row.media_type,'size':row.size,'sha256':row.sha256,
            'url':f'/api/papers/{row.room.paper_id}/rooms/{row.room_id}/attachments/{row.pk}/'}


def message_query(room):
    from django.db.models import Prefetch
    return room.messages.select_related('reply_to').prefetch_related('mentions',Prefetch('attachments',
        queryset=RoomAttachment.objects.defer('content').select_related('room')))


def message_data(row,user,identities=None):
    identities=recipient_identities(user) if identities is None else identities
    mentions=[{'id':m.recipient_id,'recipient':{**m.recipient,'label': m.recipient.get('username') or m.recipient['label']},'resolved':m.resolved,'revision':m.revision,
               'can_resolve':m.recipient_id in identities or row.actor.get('owner_id')==str(user.pk)} for m in row.mentions.all()]
    own=[m for m in mentions if not m['resolved'] and m['id'] in identities]
    reply=row.reply_to
    from .agent_inbox import public_status
    return {'id':str(row.pk),'room_id':str(row.room_id),'sequence':row.sequence,'body':row.body,'actor':display_actor(row.actor),
            'agent_requests':[public_status(r,user) for r in row.agentinboxrequest_set.select_related('agent','job','proposal')],
            'created_at':row.created_at.isoformat(),'mentions':mentions,'tagged':bool(own),
            'tagged_user':any(m['recipient']['kind']=='user' for m in own),
            'tagged_agents':[m['recipient'] for m in own if m['recipient']['kind']=='agent'],
            'tagged_comment_ids':[str(row.pk)] if own else [],
            'attachments':[attachment_data(a) for a in row.attachments.all()],
            'reply_to':{'id':str(reply.pk),'body':reply.body[:300],'actor':display_actor(reply.actor),'sequence':reply.sequence} if reply else None,
            'legacy_thread_id':str(row.legacy_thread_id) if row.legacy_thread_id else None}


@api_view(['GET','POST'])
def messages(request,paper_id,room_id):
    archive,room=enter(request,paper_id,room_id)
    if request.method=='GET':
        query=message_query(room)
        tagged=request.query_params.get('tagged','0')
        if tagged not in ('0','1'): raise ArchiveError('tagged must be 0 or 1.')
        if tagged=='1' and not request.query_params.get('around'):
            query=query.filter(mentions__recipient_id__in=recipient_identities(request.user),mentions__resolved=False).distinct()
        scope=query
        try:
            before=int(request.query_params.get('before','0'));after=int(request.query_params.get('after','0'))
        except ValueError: raise ArchiveError('Message cursors must be positive sequence numbers.')
        if before<0 or after<0 or (before and after) or (request.query_params.get('around') and (before or after)): raise ArchiveError('Use one message cursor.')
        if request.query_params.get('around'):
            target=query.filter(pk=uid(request.query_params['around'])).first()
            if target is None: raise NotFound('Message not found in this room.')
            rows=list(query.filter(sequence__gte=max(1,target.sequence-25)).order_by('sequence')[:50])
        elif after: rows=list(query.filter(sequence__gt=after).order_by('sequence')[:50])
        else:
            if before: query=query.filter(sequence__lt=before)
            rows=list(reversed(list(query.order_by('-sequence')[:50])))
        identities=recipient_identities(request.user)
        return response({'room':room_data(room,request.user,request.auth),'items':[message_data(r,request.user,identities) for r in rows],
            'has_before':bool(rows and scope.filter(sequence__lt=rows[0].sequence).exists()),
            'has_after':bool(rows and scope.filter(sequence__gt=rows[-1].sequence).exists())})
    fields(request.data,('body','reply_to','mentions','attachment_ids'))
    body=optional_text(request.data.get('body',''),32000)
    files=request.data.get('attachment_ids',[])
    if not isinstance(files,list) or len(files)>MAX_ATTACHMENTS or len(set(map(str,files)))!=len(files):
        raise ArchiveError('Attach up to5 distinct files.')
    if not body and not files: raise ArchiveError('Write a message or attach a file.')
    def send(actor):
        GeneralRoom.objects.select_for_update().get(pk=room.pk)
        tags=resolve_mentions(room,body,request.data.get('mentions'))
        reply=None
        if request.data.get('reply_to'):
            reply=room.messages.filter(pk=uid(request.data['reply_to'])).first()
            if not reply: raise NotFound('Reply message not found in this room.')
        attachments=list(RoomAttachment.objects.filter(room=room,uploaded_by=request.user,message__isnull=True,
            pk__in=[uid(key) for key in files]).defer('content'))
        if len(attachments)!=len(files): raise ArchiveError('An attachment is missing, belongs to another sender/room, or was already sent.')
        seq=(room.messages.aggregate(n=Max('sequence'))['n'] or 0)+1
        row=RoomMessage.objects.create(room=room,sequence=seq,body=body,actor=actor,reply_to=reply)
        RoomMention.objects.bulk_create([RoomMention(message=row,recipient_id=tag['id'],recipient=tag) for tag in tags])
        RoomAttachment.objects.filter(pk__in=[a.pk for a in attachments]).update(message=row)
        from .agent_inbox import enqueue_room
        enqueue_room(row,tags)
        from .email_notifications import enqueue_chat
        enqueue_chat(row, tags)
        return message_data(message_query(room).get(pk=row.pk),request.user)
    return response(mutate(request,archive,'chat_message:'+str(room.pk),send),201)


@api_view(['GET'])
def message_detail(request,paper_id,room_id,message_id):
    _,room=enter(request,paper_id,room_id)
    row=message_query(room).filter(pk=message_id).first()
    if not row: raise NotFound('Message not found in this room.')
    return response(message_data(row,request.user))


@api_view(['POST'])
def mention_action(request,paper_id,room_id,message_id):
    archive,room=enter(request,paper_id,room_id)
    fields(request.data,('recipient_id','resolved','expected_revision'))
    if type(request.data.get('resolved')) is not bool or type(request.data.get('expected_revision')) is not int:
        raise ArchiveError('Supply resolved and expected_revision.')
    def change(actor):
        row=RoomMention.objects.select_for_update().select_related('message').filter(message__room=room,
            message_id=message_id,recipient_id=request.data.get('recipient_id')).first()
        if not row: raise NotFound('Mention not found.')
        if row.recipient_id not in recipient_identities(request.user) and row.message.actor.get('owner_id')!=str(request.user.pk):
            raise PermissionDenied('Only the sender or the addressed user/agent owner can resolve this request.')
        if row.revision!=request.data['expected_revision']: raise Conflict('Request changed. Reload before resolving.')
        row.resolved=request.data['resolved']; row.revision+=1; row.resolved_by=actor
        row.save(update_fields=['resolved','revision','resolved_by'])
        return message_data(message_query(room).get(pk=message_id),request.user)
    return response(mutate(request,archive,'chat_mention:'+str(message_id),change))


@api_view(['POST'])
def read_messages(request,paper_id,room_id):
    _,room=enter(request,paper_id,room_id); human_only(request)
    fields(request.data,('sequence',))
    seq=request.data.get('sequence')
    latest=room.messages.aggregate(n=Max('sequence'))['n'] or 0
    if type(seq) is not int or not 0<=seq<=latest: raise ArchiveError('Invalid last-read sequence.')
    RoomMember.objects.filter(room=room,user=request.user,last_read_sequence__lt=seq).update(last_read_sequence=seq)
    return response({'sequence':RoomMember.objects.get(room=room,user=request.user).last_read_sequence})


@api_view(['GET'])
def legacy_location(request,paper_id,room_id):
    _,room=enter(request,paper_id,room_id)
    query=room.messages.filter(legacy_thread_id=uid(request.query_params.get('thread_id')))
    if request.query_params.get('comment_id'): query=query.filter(legacy_comment_id=request.query_params['comment_id'])
    row=query.order_by('sequence').first()
    if not row: raise NotFound('Historical message not found.')
    return response({'message_id':str(row.pk)})


@api_view(['GET','POST'])
def access_requests(request,paper_id,room_id):
    archive,room=enter(request,paper_id,room_id,member=False)
    if request.method=='GET':
        rows=room.access_requests.select_related('room','requester').filter(status='pending',requester_id__in=valid_users(paper_id).values('user_id')).order_by('created_at','id')
        return response({'items':[request_data(row,request.user) for row in rows[:100]]})
    fields(request.data,('note',))
    if room.members.filter(user=request.user).exists(): raise ArchiveError('You are already a room member.')
    note=optional_text(request.data.get('note',''),1000)
    def create(actor):
        GeneralRoom.objects.select_for_update().get(pk=room.pk)
        row,_=RoomAccessRequest.objects.get_or_create(room=room,requester=request.user,status='pending',
            defaults={'note':note,'actor':actor})
        return request_data(row,request.user)
    return response(mutate(request,archive,'chat_access_request:'+str(room.pk),create),201)


@api_view(['POST'])
def access_request_action(request,paper_id,room_id,request_id):
    archive,room=enter(request,paper_id,room_id,member=False)
    fields(request.data,('action','expected_revision'))
    action=request.data.get('action')
    if action not in ('approve','decline','cancel'): raise ArchiveError('Choose approve, decline or cancel.')
    def decide(actor):
        GeneralRoom.objects.select_for_update().get(pk=room.pk)
        row=room.access_requests.select_for_update().filter(pk=request_id).first()
        if not row: raise NotFound('Access request not found.')
        if (action=='cancel' and row.requester_id!=request.user.pk) or (action!='cancel' and not has_room_access(room,request.user,request.auth)):
            raise PermissionDenied('A room member must decide access; only the requester can cancel.')
        if type(request.data.get('expected_revision')) is not int or row.revision!=request.data['expected_revision'] or row.status!='pending':
            raise Conflict('Access request already changed. Reload its status.')
        if action=='approve':
            add_member(room,row.requester_id,actor); row.refresh_from_db()
        else:
            row.status='declined' if action=='decline' else 'cancelled'; row.revision+=1; row.decided_by=actor
            row.save(update_fields=['status','revision','decided_by','updated_at'])
        return request_data(row,request.user)
    return response(mutate(request,archive,'chat_access_decision:'+str(request_id),decide))


def decode_attachment(data):
    name=data.get('name')
    if not isinstance(name,str) or not name.strip() or len(name)>120 or any(ord(c)<32 or c in '/\\' for c in name):
        raise ArchiveError('Use a filename of at most120 characters without path separators.')
    ext=PurePath(name).suffix.lower()
    types={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg',
           '.tex':'text/plain','.txt':'text/plain','.md':'text/plain','.csv':'text/csv'}
    if ext not in types: raise ArchiveError('Attach PDF, PNG/JPEG, LaTeX, text, Markdown or CSV files.')
    encoded=data.get('content_base64')
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_ATTACHMENT+2)//3): raise ArchiveError('Attachment exceeds10 MiB.')
    try: content=base64.b64decode(encoded,validate=True)
    except (binascii.Error,ValueError): raise ArchiveError('Invalid base64 attachment.')
    if not content or len(content)>MAX_ATTACHMENT: raise ArchiveError('Attachments must contain1 byte to10 MiB.')
    if ext=='.pdf':
        if not content.startswith(b'%PDF-') or b'%%EOF' not in content[-2048:]: raise ArchiveError('The file is not a complete PDF.')
    elif ext in ('.png','.jpg','.jpeg'):
        from PIL import Image
        try:
            with Image.open(io.BytesIO(content)) as im:
                if im.format!=('PNG' if ext=='.png' else 'JPEG') or im.width*im.height>16_000_000: raise ValueError()
                im.verify()
        except Exception: raise ArchiveError('The image is invalid or exceeds16 million pixels.')
    else:
        try: text=content.decode('utf-8')
        except UnicodeDecodeError: raise ArchiveError('Text attachments must use UTF-8.')
        if '\x00' in text: raise ArchiveError('Text attachments cannot contain null bytes.')
    digest=hashlib.sha256(content).hexdigest()
    if data.get('sha256') is not None and data['sha256']!=digest: raise ArchiveError('Attachment checksum does not match.')
    return name,types[ext],content,digest


@api_view(['GET','POST'])
def attachment_upload(request,paper_id,room_id):
    archive,room=enter(request,paper_id,room_id)
    if request.method=='GET':
        rows=room.attachments.filter(uploaded_by=request.user,message__isnull=True).defer('content').select_related('room').order_by('created_at')[:50]
        return response({'items':[attachment_data(row) for row in rows]})
    fields(request.data,('name','content_base64','sha256'))
    name,kind,content,digest=decode_attachment(request.data)
    def upload(actor):
        GeneralRoom.objects.select_for_update().get(pk=room.pk)
        if room.attachments.filter(uploaded_by=request.user,message__isnull=True).count()>=50:
            raise ArchiveError('Too many unsent uploads in this room. Remove unused attachments first.')
        row=RoomAttachment.objects.create(room=room,uploaded_by=request.user,name=name,media_type=kind,
            size=len(content),sha256=digest,content=content)
        return attachment_data(row)
    return response(mutate(request,archive,'chat_upload:'+str(room.pk),upload),201)


@api_view(['GET','DELETE'])
def attachment_download(request,paper_id,room_id,attachment_id):
    archive,room=enter(request,paper_id,room_id)
    if request.method=='DELETE':
        fields(request.data, ())
        def remove(actor):
            row=room.attachments.defer('content').filter(pk=attachment_id).first()
            if not row: raise NotFound('Attachment not found.')
            if row.message_id or row.uploaded_by_id!=request.user.pk:
                raise PermissionDenied('Only your unsent attachments can be removed.')
            row.delete()
            return {'deleted':True}
        return response(mutate(request,archive,'chat_upload_remove:'+str(attachment_id),remove))
    row=room.attachments.defer('content').filter(pk=attachment_id).first()
    if not row or (not row.message_id and row.uploaded_by_id!=request.user.pk): raise NotFound('Attachment not found.')
    content=bytes(row.content)
    if hashlib.sha256(content).hexdigest()!=row.sha256: raise ArchiveError('Stored attachment checksum failed.')
    inline=request.query_params.get('inline')=='1' and row.media_type in ('image/png','image/jpeg') and row.message_id
    result=HttpResponse(content,content_type=row.media_type)
    result['Content-Disposition']=content_disposition_header(not inline,row.name)
    result['Cache-Control']='private, no-store';result['X-Content-Type-Options']='nosniff'
    return result
