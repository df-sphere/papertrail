"""Paper rooms and personal reminders, with retained database-only writes."""
import fcntl
from uuid import uuid4

from django.db import transaction
from django.db.models import Q, Count, OuterRef, Subquery
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .archive import ArchiveError, Conflict, canonical, fingerprint, text_value, timestamp, uid
from .auth import attribution
from .agent_permissions import require
from .comments import resolve_recipient
from .models import Agent, Membership, Reminder, GeneralRoom, RoomThread, RoomThreadView, CollaborationEvent
from .recipients import recipient_identities, tag_details, tagged_comments
from .views import access, require_root, human_only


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


def mutate(request, archive, action, callback, *, authorize=None):
    key = uid(request.headers.get('Idempotency-Key', ''))
    actor = dict(attribution(request))
    digest = fingerprint(canonical({'actor': actor['id'], 'action': action, 'body': request.data}))
    archive.private.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (archive.private / (archive.paper_id + '.community.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with transaction.atomic():
            if authorize is not None:
                authorize()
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


def room_json(row, attention_count=0):
    return {'id': str(row.pk), 'paper_id': str(row.paper_id), 'title': row.title, 'actor': row.actor,
        'created_at': row.created_at.isoformat(), 'thread_count': getattr(row, 'thread_count', 0),
        'attention_count': attention_count}


def expanded_view(row):
    saved = getattr(row, 'viewer_expanded', None)
    return not row.resolved if saved is None else saved


def thread_json(row, identities=None):
    value = {'id': str(row.pk), 'room_id': str(row.room_id), 'revision': row.revision,
        'resolved': row.resolved, 'comments': row.comments, 'created_at': row.created_at.isoformat(),
        'updated_at': row.updated_at.isoformat()}
    if identities is not None:
        value.update(expanded=expanded_view(row), **tag_details(row.comments, identities))
    return value


def thread_query(room, request):
    query = room.threads.all()
    if not isinstance(request.auth, Agent):
        query = query.annotate(viewer_expanded=Subquery(RoomThreadView.objects.filter(
            thread_id=OuterRef('pk'), user=request.user).values('expanded')[:1]))
    return query


def decorate_thread(result, room, request, identities):
    # Personal state is read after idempotent shared writes, never retained in
    # CollaborationEvent results or copied from another actor's receipt.
    value = dict(result)
    row = thread_query(room, request).get(pk=result['id'])
    value.update(expanded=expanded_view(row), **tag_details(result['comments'], identities))
    return value


def flag(request, name):
    value = request.query_params.get(name, '0')
    if value not in ('0', '1'):
        raise ArchiveError(f'{name} must be 0 or 1.')
    return value == '1'


def paginated(query, request, serialize, *, ascending=False, cursor_query=None):
    cursor = request.query_params.get('before')
    if cursor:
        row = (query if cursor_query is None else cursor_query).filter(pk=uid(cursor)).first()
        if not row:
            raise NotFound('The list cursor does not belong to this paper or room.')
        date_filter = 'created_at__gt' if ascending else 'created_at__lt'
        query = query.filter(Q(**{date_filter: row.created_at}) | Q(created_at=row.created_at, id__gt=row.pk))
    rows = list(query[:51])
    return {'items': [serialize(row) for row in rows[:50]],
        'next_cursor': str(rows[49].pk) if len(rows) > 50 else None}


def find_room(paper_id, room_id, request):
    from .models import RoomMember
    row = GeneralRoom.objects.filter(pk=room_id, paper_id=paper_id, members__user=request.user).first()
    from .room_presence import has_room_access
    if not row or not has_room_access(row,request.user,request.auth):
        raise NotFound('Room not found in this paper.')
    return row


def new_comment(paper_id, data, actor):
    return {'id': str(uuid4()), 'body': text_value(data.get('body'), 10000), 'actor': actor,
        'recipient': resolve_recipient(paper_id, data.get('recipient')), 'created_at': timestamp()}


@api_view(['GET', 'POST'])
def room_threads(request, paper_id, room_id):
    archive = access(request, paper_id)
    require(request, 'comments')
    room = find_room(paper_id, room_id, request)
    identities = recipient_identities(request.user)
    if request.method == 'GET':
        all_threads = thread_query(room, request)
        query = all_threads.filter(resolved=False) if flag(request, 'hide_resolved') else all_threads
        targets = [row.pk for row in room.threads.filter(resolved=False).only('comments')
                   if tagged_comments(row.comments, identities)]
        if flag(request, 'tagged'):
            query = query.filter(pk__in=targets)
        return response({'room': room_json(room, len(targets)), **paginated(query, request,
            lambda row: thread_json(row, identities), cursor_query=all_threads)})
    return response({'detail': 'Use this room’s messages endpoint to send a message.', 'messages_url': f'/api/papers/{paper_id}/rooms/{room_id}/messages/'}, 410)



@api_view(['GET', 'POST'])
def room_thread(request, paper_id, room_id, thread_id):
    archive = access(request, paper_id)
    require(request, 'comments')
    room = find_room(paper_id, room_id, request)
    identities = recipient_identities(request.user)
    row = thread_query(room, request).filter(pk=thread_id).first()
    if not row:
        raise NotFound('Discussion not found in this room.')
    if request.method == 'GET':
        return response(thread_json(row, identities))
    return response({'detail': 'Use the room messages endpoint and per-message mention resolution.'}, 410)


@api_view(['PATCH'])
def thread_view(request, paper_id, room_id, thread_id):
    access(request, paper_id)
    human_only(request, 'account')
    room = find_room(paper_id, room_id, request)
    if not room.threads.filter(pk=thread_id).exists():
        raise NotFound('Discussion not found in this room.')
    fields(request.data, ('expanded',))
    if type(request.data.get('expanded')) is not bool:
        raise ArchiveError('expanded must be true or false.')
    # Atomic per-row upsert on SQLite/PostgreSQL: unrelated threads/users cannot
    # overwrite each other, and no discussion revision or event is created.
    RoomThreadView.objects.bulk_create([RoomThreadView(user=request.user, thread_id=thread_id,
        expanded=request.data['expanded'])], update_conflicts=True, update_fields=['expanded'],
        unique_fields=['user', 'thread'])
    return response({'expanded': request.data['expanded']})
