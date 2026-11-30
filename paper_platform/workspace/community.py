"""Paper rooms and personal reminders, with retained database-only writes."""
import fcntl
from uuid import uuid4

from django.db import transaction
from django.db.models import Q, Count
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .archive import ArchiveError, Conflict, canonical, fingerprint, text_value, timestamp, uid
from .auth import attribution
from .agent_permissions import require
from .comments import resolve_recipient
from .models import Membership, Reminder, GeneralRoom, RoomThread, CollaborationEvent
from .views import access, require_root


def response(value, status=200):
    return Response(value, status=status, headers={'Cache-Control': 'private, no-store'})


def selected_user(request, paper_id):
    identity = request.query_params.get('user_id', str(request.user.pk))
    if identity != str(request.user.pk):
        require_root(request, 'users')
    membership = Membership.objects.select_related('user').filter(
        paper_id=paper_id, user__is_active=True, user_id=int(identity) if identity.isdigit() and len(identity) < 19 else -1).first()
    if not membership:
        raise NotFound('Paper participant not found.')
    return membership.user


def fields(body, allowed):
    if not isinstance(body, dict) or set(body) - set(allowed):
        raise ArchiveError('Provide only the documented fields for this action.')


def optional_text(value, limit=10000):
    if not isinstance(value, str) or len(value) > limit:
        raise ArchiveError(f'Text must contain at most {limit} characters.')
    return value.strip()


def mutate(request, archive, action, callback):
    key = uid(request.headers.get('Idempotency-Key', ''))
    actor = dict(attribution(request))
    digest = fingerprint(canonical({'actor': actor['id'], 'action': action, 'body': request.data}))
    archive.private.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (archive.private / (archive.paper_id + '.community.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with transaction.atomic():
            old = CollaborationEvent.objects.filter(paper_id=archive.paper_id, request_id=key).first()
            if old:
                if old.request_hash != digest:
                    raise Conflict('Request identifier reused for a different operation.')
                return old.result
            result = callback(actor)
            CollaborationEvent.objects.create(paper_id=archive.paper_id, request_id=key,
                request_hash=digest, actor=actor, action=action.split(':')[0], result=result)
            return result


def reminder_json(row, viewer):
    return {'id': str(row.pk), 'paper_id': str(row.paper_id), 'owner_id': str(row.owner_id),
        'title': row.title, 'notes': row.notes, 'status': row.status, 'revision': row.revision,
        'actor': row.actor, 'created_at': row.created_at.isoformat(), 'updated_at': row.updated_at.isoformat(),
        'can_edit': row.owner_id == viewer.pk}


@api_view(['POST'])
def reminder_create(request, paper_id):
    archive = access(request, paper_id)
    require(request, 'reminders')
    fields(request.data, ('title', 'notes'))
    def create(actor):
        row = Reminder.objects.create(paper_id=paper_id, owner=request.user, actor=actor,
            title=text_value(request.data.get('title'), 240), notes=optional_text(request.data.get('notes', '')))
        return reminder_json(row, request.user)
    return response(mutate(request, archive, 'reminder_create', create), 201)


@api_view(['POST'])
def reminder_update(request, paper_id, reminder_id):
    archive = access(request, paper_id)
    require(request, 'reminders')
    if not Reminder.objects.filter(pk=reminder_id, paper_id=paper_id, owner=request.user).exists():
        raise NotFound('Your reminder was not found.')
    fields(request.data, ('title', 'notes', 'status', 'expected_revision'))
    def update(actor):
        row = Reminder.objects.select_for_update().get(pk=reminder_id, paper_id=paper_id, owner=request.user)
        if type(request.data.get('expected_revision')) is not int or request.data['expected_revision'] != row.revision:
            raise Conflict('The reminder changed. Reload it before saving.')
        if 'title' in request.data:
            row.title = text_value(request.data['title'], 240)
        if 'notes' in request.data:
            row.notes = optional_text(request.data['notes'])
        if 'status' in request.data:
            if request.data['status'] not in ('open', 'in_progress', 'done'):
                raise ArchiveError('Choose Open, In progress or Done.')
            row.status = request.data['status']
        row.actor = actor
        row.revision += 1
        row.save()
        return reminder_json(row, request.user)
    return response(mutate(request, archive, 'reminder_update:' + str(reminder_id), update))


def room_json(row):
    return {'id': str(row.pk), 'paper_id': str(row.paper_id), 'title': row.title, 'actor': row.actor,
        'created_at': row.created_at.isoformat(), 'thread_count': getattr(row, 'thread_count', 0)}


def thread_json(row):
    return {'id': str(row.pk), 'room_id': str(row.room_id), 'revision': row.revision,
        'resolved': row.resolved, 'comments': row.comments, 'created_at': row.created_at.isoformat(),
        'updated_at': row.updated_at.isoformat()}


def paginated(query, request, serialize, *, ascending=False):
    cursor = request.query_params.get('before')
    if cursor:
        row = query.filter(pk=uid(cursor)).first()
        if not row:
            raise NotFound('The list cursor does not belong to this paper or room.')
        date_filter = 'created_at__gt' if ascending else 'created_at__lt'
        query = query.filter(Q(**{date_filter: row.created_at}) | Q(created_at=row.created_at, id__gt=row.pk))
    rows = list(query[:51])
    return {'items': [serialize(row) for row in rows[:50]],
        'next_cursor': str(rows[49].pk) if len(rows) > 50 else None}


@api_view(['GET', 'POST'])
def rooms(request, paper_id):
    archive = access(request, paper_id)
    require(request, 'comments')
    if request.method == 'GET':
        return response(paginated(GeneralRoom.objects.filter(paper_id=paper_id).annotate(thread_count=Count('threads')),
            request, room_json, ascending=True))
    fields(request.data, ('title',))
    def create(actor):
        return room_json(GeneralRoom.objects.create(paper_id=paper_id, title=text_value(request.data.get('title'), 120), actor=actor))
    return response(mutate(request, archive, 'room_create', create), 201)


def find_room(paper_id, room_id):
    row = GeneralRoom.objects.filter(pk=room_id, paper_id=paper_id).first()
    if not row:
        raise NotFound('Room not found in this paper.')
    return row


def new_comment(paper_id, data, actor):
    return {'id': str(uuid4()), 'body': text_value(data.get('body'), 10000), 'actor': actor,
        'recipient': resolve_recipient(paper_id, data.get('recipient')), 'created_at': timestamp()}


@api_view(['GET', 'POST'])
def room_threads(request, paper_id, room_id):
    archive = access(request, paper_id)
    require(request, 'comments')
    room = find_room(paper_id, room_id)
    if request.method == 'GET':
        return response({'room': room_json(room), **paginated(room.threads.all(), request, thread_json)})
    fields(request.data, ('body', 'recipient'))
    def create(actor):
        return thread_json(RoomThread.objects.create(room=room, comments=[new_comment(paper_id, request.data, actor)]))
    return response(mutate(request, archive, 'room_thread:' + str(room_id), create), 201)


@api_view(['GET', 'POST'])
def room_thread(request, paper_id, room_id, thread_id):
    archive = access(request, paper_id)
    require(request, 'comments')
    room = find_room(paper_id, room_id)
    row = room.threads.filter(pk=thread_id).first()
    if not row:
        raise NotFound('Discussion not found in this room.')
    if request.method == 'GET':
        return response(thread_json(row))
    fields(request.data, ('action', 'body', 'recipient', 'resolved', 'expected_revision'))
    def update(actor):
        row = room.threads.select_for_update().get(pk=thread_id)
        if request.data.get('action') == 'reply':
            row.comments = [*row.comments, new_comment(paper_id, request.data, actor)]
            if len(canonical(row.comments)) > 1024 * 1024:
                raise ArchiveError('This discussion is full. Start a new conversation in the room.')
        elif request.data.get('action') == 'resolve':
            if type(request.data.get('expected_revision')) is not int or request.data['expected_revision'] != row.revision:
                raise Conflict('The discussion changed. Read its latest replies before changing its status.')
            if type(request.data.get('resolved')) is not bool:
                raise ArchiveError('Choose whether to resolve or reopen the discussion.')
            row.resolved = request.data['resolved']
        else:
            raise ArchiveError('Choose reply or resolve.')
        row.revision += 1
        row.save()
        return thread_json(row)
    return response(mutate(request, archive, 'room_action:' + str(thread_id), update))
