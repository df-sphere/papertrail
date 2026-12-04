"""Private conversations and a leased, outbound worker protocol. No model calls here."""
import copy
import base64
import binascii
import hashlib
import json
import re
import secrets
import sqlite3
import time
from datetime import timedelta
from uuid import uuid4, uuid5, NAMESPACE_URL

from django.db import transaction, connection, OperationalError
from django.db.models import F, Max, Q
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .archive import ArchiveError, Conflict, canonical, fingerprint, uid, text_value
from .auth import attribution
from .agent_permissions import active_chain, effective, require, can_commit_without_review
from .models import (Agent, AgentService, ChatConversation, ChatJob, ChatMessage,
                     ChatApproval, EditorDraft, EditorDraftRevision, EditorDraftUpload)
from .views import access, human_only
from .agent_inbox import serialized_claim

LIVE_SECONDS = 45
LEASE_SECONDS = 90
ACTIVE = ('running', 'waiting_approval', 'waiting_input')
TERMINAL = ('completed', 'failed', 'cancelled', 'interrupted')


def key(request):
    return uid(request.headers.get('Idempotency-Key', ''))


def digest(request):
    return fingerprint(canonical({'user': request.user.pk, 'path': request.path, 'body': request.data}))


def bounded(value, limit, label, *, blank=True):
    if not isinstance(value, str) or len(value) > limit or (not blank and not value.strip()):
        raise ArchiveError(f'{label} must be text of at most {limit} characters.')
    return value


def restrict_job(request, job):
    """A runtime receives this token, never its worker's account-level secret."""
    if job.kind == 'inbox':
        from .agent_inbox import worker_check
        worker_check(request, job)
    prefix = f'/api/papers/{job.conversation.paper_id}/'
    read = request.method in ('GET', 'HEAD', 'OPTIONS')
    path = request.path
    if path in ('/api/schema/', '/api/capabilities/', '/api/chat/context/') and read:
        return
    if not path.startswith(prefix):
        raise PermissionDenied('This runtime credential is restricted to its current paper request.')
    suffix = path[len(prefix):]
    draft_id = job.context.get('draft_id')
    if suffix.startswith('drafts/'):
        if draft_id and suffix == f'drafts/{draft_id}/' and (read or request.method == 'PATCH'):
            return
        raise PermissionDenied('This request can access only its attached editor draft.')
    if suffix.startswith('chat/') or suffix.startswith('conflicts/'):
        raise PermissionDenied('This runtime cannot access private conversations or unrelated reviews.')
    if suffix.startswith('staging/') or suffix.startswith('merges/'):
        own = job.proposal_id and suffix.startswith(f'staging/{job.proposal_id}/')
        if read and own:
            return
        if job.kind == 'initialize' or draft_id:
            raise PermissionDenied('Editor assistance only updates the attached draft; it cannot publish.')
        creation_retry = job.proposal_id and str(job.proposal.request_id) == request.headers.get('Idempotency-Key')
        if suffix == 'staging/' and request.method == 'POST' and (not job.proposal_id or creation_retry):
            if job.kind != 'inbox' and (request.data.get('branch') != job.context.get('branch') or
                    request.data.get('expected_head') != job.context.get('base_commit') or
                    request.data.get('merge_source_branch')):
                raise PermissionDenied('Start this request at its selected branch and base commit.')
            if job.review_first and request.data.get('review_first', True) is not True:
                raise PermissionDenied('This chat request requires human review.')
            return
        if own and request.method == 'POST' and not suffix.endswith('/credential/'):
            if request.data.get('action') in ('reject', 'request_changes') or (
                    job.review_first and request.data.get('action') == 'publish'):
                raise PermissionDenied('This chat request cannot approve or publish its own review.')
            return
        raise PermissionDenied('This credential can change only the proposal for its current request.')
    if read:
        return
    if job.kind == 'inbox' and suffix == 'branches/' and request.method == 'POST':
        if request.data.get('base_commit') != job.context.get('base_commit'):
            raise PermissionDenied('Fork from the selected request commit.')
        return
    if job.kind == 'inbox' and (suffix.startswith('rooms/') or suffix.startswith('discussions/')):
        raise PermissionDenied('Return your final answer; the inbox service posts it once to the source conversation.')
    if suffix == 'edit/preview/' and request.method == 'POST':
        return
    if job.kind != 'initialize' and not draft_id and (
            suffix.startswith('discussions/') or suffix.startswith('rooms/') or suffix.startswith('reminders/')):
        return
    raise PermissionDenied('Prepare content changes together in this request’s staging proposal.')


@api_view(['GET'])
def context_view(request):
    job = getattr(request, 'chat_job', None)
    if not job:
        return Response({'job': None})
    access(request, job.conversation.paper_id)
    result = job_data(job, full=True)
    if job.context.get('draft_snapshot') and job.context.get('draft_id'):
        result['context'] = {**job.context, 'draft_snapshot': hydrate_buffer(job.context['draft_id'], job.context['draft_snapshot'])}
    return Response({'job': {**result, 'paper_id': str(job.conversation.paper_id), 'chat_id': str(job.conversation_id)}})


def boolean(value, label):
    if type(value) is not bool:
        raise ArchiveError(label + ' must be true or false.')
    return value


def own_agent(request):
    if not isinstance(request.auth, Agent) or getattr(request, 'chat_job', None) or getattr(request, 'staging_credential', None):
        raise PermissionDenied('A registered worker requires its account-level agent credential.')
    return request.auth


def live(service):
    return service.stopped_at is None and service.last_seen > timezone.now() - timedelta(seconds=LIVE_SECONDS)


def service_data(service):
    valid = active_chain(service.agent)
    status = ('disconnected' if not live(service) or not valid else 'paused' if service.paused else
              'needs_attention' if not service.runtime_ready else 'working' if service.active_job else 'ready')
    return dict(id=str(service.pk), agent_id=str(service.agent_id), agent_name=service.agent.name,
                provider=service.provider, label=service.label, machine=service.machine,
                working_directory=service.working_directory, status=status, paused=service.paused,
                error=service.error, last_seen=service.last_seen,
                can_commit_without_review=valid and can_commit_without_review(service.agent))


def job_data(job, *, full=False):
    context = job.context if full else {k: v for k, v in job.context.items() if k not in ('draft_snapshot', 'attachments')}
    if not full and job.context.get('attachments'):
        context['attachments'] = [{'name': item['name']} for item in job.context['attachments']]
    return dict(id=str(job.pk), kind=job.kind, body=job.body, context=context,
                status=job.status, detail=job.detail, review_first=job.review_first,
                proposal_id=str(job.proposal_id) if job.proposal_id else None,
                created_at=job.created_at, updated_at=job.updated_at, attempt=job.attempt)


def approval_data(row):
    return dict(id=str(row.pk), job_id=str(row.job_id), kind=row.kind, payload=row.payload,
                status=row.status, answer=row.answer, expires_at=row.expires_at)


def message_data(row):
    return dict(id=row.pk, role=row.role, body=row.body, metadata=row.metadata,
                job_id=str(row.job_id) if row.job_id else None, created_at=row.created_at)


def input_exchange(item):
    """Readable, paired questions/answers from the retained private decision."""
    questions = item.payload.get('questions', [])
    answer = item.answer if isinstance(item.answer, dict) else {}
    pairs = []
    for question in questions if isinstance(questions, list) else []:
        if not isinstance(question, dict) or not isinstance(question.get('question'), str):
            continue
        identity = str(question.get('id', ''))
        value = answer.get(identity, '')
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        pairs.append({'id': identity, 'question': question['question'],
                      'answer': '[Private answer]' if question.get('isSecret') is True else text})
    return {'approval_id': str(item.pk), 'questions': pairs}


def input_message(item):
    exchange = input_exchange(item)
    body = '\n\n'.join(f'Agent question{(" " + str(index + 1)) if len(exchange["questions"]) > 1 else ""}:\n'
                       f'{pair["question"]}\n\nYour answer:\n{pair["answer"] or "No answer provided."}'
                       for index, pair in enumerate(exchange['questions']))
    return {'role': 'user', 'body': body or 'You answered the agent.',
            'metadata': {'input_exchange': exchange}}


def messages_data(rows):
    # Older releases kept the exchange in ChatApproval but emitted only a generic
    # status message. Enrich those existing IDs at read time: no migration, replay,
    # extra messages or pagination changes, and no per-message database query.
    old = [row for row in rows if row.role == 'system' and row.body == 'You answered the agent.'
           and not row.metadata.get('input_exchange') and row.job_id]
    recovered = {}
    if old:
        approvals = ChatApproval.objects.filter(job_id__in={row.job_id for row in old}, kind='input', status='answer')
        recovered = {uuid5(NAMESPACE_URL, 'approval:'+str(item.pk)): input_message(item) for item in approvals}
    return [{**message_data(row), **recovered.get(row.event_id, {})} for row in rows]


def expire(service):
    now = timezone.now()
    expired = ChatJob.objects.filter(conversation__service=service, status__in=ACTIVE, lease_until__lte=now)
    ids = list(expired.values_list('pk', flat=True))
    if ids:
        expired.update(status='interrupted', token_hash=None,
                       detail='Worker connection was lost. Inspect saved work before resuming.', updated_at=now)
        ChatApproval.objects.filter(job_id__in=ids, status='pending').update(status='expired')
        AgentService.objects.filter(pk=service.pk, active_job__in=ids).update(active_job=None)
        service.refresh_from_db()
    ChatApproval.objects.filter(job__conversation__service=service, status='pending', expires_at__lte=now).update(status='expired')
    # A cancelled worker may die before acknowledging process termination. Its
    # lease still bounds how long the service slot remains reserved.
    stale = ChatJob.objects.filter(conversation__service=service, status__in=TERMINAL, lease_until__lte=now)
    if AgentService.objects.filter(pk=service.pk, active_job__in=stale.values('pk')).update(active_job=None):
        service.refresh_from_db()


def conversation(request, paper_id, chat_id):
    access(request, paper_id)
    row = ChatConversation.objects.select_related('service__agent').filter(
        pk=chat_id, paper_id=paper_id, owner=request.user).first()
    if not row or isinstance(request.auth, Agent) and row.service.agent_id != request.auth.pk:
        raise NotFound('Conversation not found.')
    return row


def chat_data(row):
    latest = row.jobs.order_by('-created_at', '-id').first()
    active = row.jobs.filter(status__in=(*ACTIVE, 'queued')).first()
    message_id = row.messages.aggregate(last=Max('id'))['last'] or 0
    return dict(id=str(row.pk), paper_id=str(row.paper_id), title=row.title, branch=row.branch,
                service_id=str(row.service_id), session_id=row.session_id, archived=row.archived,
                paused=row.paused, client_state=row.client_state, last_message_id=message_id,
                job=job_data(active or latest) if active or latest else None,
                created_at=row.created_at, updated_at=row.updated_at)


@api_view(['GET', 'POST'])
def services_view(request):
    if request.method == 'GET':
        rows = AgentService.objects.select_related('agent').filter(agent__owner=request.user)
        if isinstance(request.auth, Agent):
            rows = rows.filter(agent=request.auth)
        return Response({'items': [service_data(r) for r in rows]})
    agent = own_agent(request)
    data = request.data
    identity, instance = uid(data.get('id', '')), uid(data.get('instance', ''))
    provider = data.get('provider')
    if provider not in ('codex', 'claude'):
        raise ArchiveError('Choose codex or claude for the service provider.')
    values = dict(provider=provider, label=text_value(data.get('label'), 120),
                  machine=text_value(data.get('machine'), 240),
                  working_directory=text_value(data.get('working_directory'), 2000),
                  runtime_ready=boolean(data.get('runtime_ready', False), 'runtime_ready'),
                  error=bounded(data.get('error', ''), 2000, 'Runtime error'), last_seen=timezone.now(), stopped_at=None)
    with transaction.atomic():
        old = AgentService.objects.select_for_update().filter(pk=identity).first()
        if old:
            if old.agent_id != agent.pk:
                raise NotFound('Service not found.')
            if str(old.instance) != instance and (live(old) or old.active_job and
                    ChatJob.objects.filter(pk=old.active_job, status__in=ACTIVE, lease_until__gt=timezone.now()).exists()):
                raise Conflict('This service still has a recent heartbeat or an active request. Stop the previous worker. '
                               'After an unexpected exit, allow up to 90 seconds for its reservation to expire.')
            if old.provider != provider:
                raise Conflict('A service cannot change its runtime provider.')
            for name, value in values.items():
                setattr(old, name, value)
            old.instance = instance
            old.save()
            row = old
        else:
            row = AgentService.objects.create(pk=identity, instance=instance, agent=agent, **values)
    return Response(service_data(row), status=201)


def worker_service(request, service_id, *, lock=False):
    agent = own_agent(request)
    rows = AgentService.objects.select_related('agent').filter(pk=service_id, agent=agent)
    if lock:
        if connection.vendor == 'sqlite':
            # SQLite ignores select_for_update. Reserve the writer before any
            # transactional read so chat autosaves cannot cause a lock upgrade.
            rows.update(last_seen=F('last_seen'))
        rows = rows.select_for_update()
    row = rows.first()
    if not row:
        raise NotFound('Service not found.')
    if str(row.instance) != request.data.get('instance'):
        raise Conflict('Worker instance has been replaced. Stop this process.')
    return row


@api_view(['POST', 'PATCH'])
def service_view(request, service_id):
    if request.method == 'PATCH':
        human_only(request)
        row = AgentService.objects.select_related('agent').filter(pk=service_id, agent__owner=request.user).first()
        if not row:
            raise NotFound()
        row.paused = boolean(request.data.get('paused'), 'paused')
        row.save(update_fields=['paused'])
        return Response(service_data(row))
    ready = boolean(request.data.get('runtime_ready', False), 'runtime_ready')
    error = bounded(request.data.get('error', ''), 2000, 'Runtime error')
    action = request.data.get('action', 'heartbeat')
    if action not in ('heartbeat', 'stop'):
        raise ArchiveError('Choose heartbeat or stop.')
    # Compatibility with already-running 0.22 workers, which send this exact
    # shutdown notice but predate the explicit stop action.
    stopping = action == 'stop' or ('action' not in request.data and not ready and
                                  error == 'Worker stopped. Start it to receive messages.')
    with transaction.atomic():
        row = worker_service(request, service_id, lock=True)
        if row.stopped_at and not stopping:
            raise Conflict('This worker has stopped. Register a new instance before sending heartbeats.')
        expire(row)
        now = timezone.now()
        if stopping:
            # The worker sends this only after its native subprocess has closed.
            # Preserve partial results; never automatically replay interrupted work.
            jobs = ChatJob.objects.filter(conversation__service=row, instance=row.instance, status__in=ACTIVE)
            ids = list(jobs.values_list('pk', flat=True))
            jobs.update(status='interrupted', token_hash=None, lease_until=now, updated_at=now,
                        detail='Worker stopped. Inspect saved work before resuming.')
            ChatApproval.objects.filter(job_id__in=ids, status='pending').update(status='expired')
            row.stopped_at, row.active_job = now, None
            row.runtime_ready = False
            row.error = 'Worker stopped. Start it to receive messages.'
        else:
            row.runtime_ready, row.error = ready, error
            ChatJob.objects.filter(conversation__service=row, instance=row.instance, status__in=ACTIVE,
                                   lease_until__gt=now).update(lease_until=now+timedelta(seconds=LEASE_SECONDS))
            from .agent_inbox import eligible, cancel_requests
            from .models import AgentInboxRequest
            for item in AgentInboxRequest.objects.filter(job__conversation__service=row,status='working'):
                if eligible(item) and item.job.status in ACTIVE:
                    AgentInboxRequest.objects.filter(pk=item.pk,status='working').update(lease_until=now+timedelta(seconds=LEASE_SECONDS))
                elif not eligible(item):
                    cancel_requests(AgentInboxRequest.objects.filter(pk=item.pk),'Automatic replies or source access revoked.')
        row.last_seen = now
        row.save(update_fields=['runtime_ready', 'last_seen', 'error', 'stopped_at', 'active_job'])
    return Response(service_data(row))


@api_view(['GET', 'POST'])
def chats_view(request, paper_id):
    archive = access(request, paper_id)
    if request.method == 'GET':
        services = list(AgentService.objects.select_related('agent').filter(agent__owner=request.user))
        services = [s for s in services if str(paper_id) in s.agent.paper_ids and
                    (not isinstance(request.auth, Agent) or s.agent_id == request.auth.pk)]
        for service in services:
            expire(service)
        rows = ChatConversation.objects.filter(paper_id=paper_id, owner=request.user, service__in=services,inbox_scope='')
        if request.query_params.get('archived') != '1':
            rows = rows.filter(archived=False)
        return Response({'items': [chat_data(r) for r in rows[:200]],
                         'services': [service_data(s) for s in services]})
    if isinstance(request.auth, Agent):
        own_agent(request)
    identity, hashed = key(request), digest(request)
    old = ChatConversation.objects.filter(pk=identity).first()
    if old:
        if old.owner_id != request.user.pk or old.paper_id != paper_id:
            raise NotFound()
        if isinstance(request.auth, Agent) and old.service.agent_id != request.auth.pk:
            raise NotFound()
        if old.creation_hash != hashed:
            raise Conflict('Chat creation identifier was reused with different options.')
        return Response(chat_data(old), status=201)
    service = AgentService.objects.select_related('agent').filter(pk=uid(request.data.get('service_id', '')),
                                                               agent__owner=request.user).first()
    if not service or not active_chain(service.agent) or str(paper_id) not in service.agent.paper_ids:
        raise ArchiveError('Select an active agent service with access to this paper.')
    if isinstance(request.auth, Agent) and service.agent_id != request.auth.pk:
        raise PermissionDenied('A worker can initialize only its own conversations.')
    branch = request.data.get('branch', 'master')
    head = archive.head(branch)
    session_id = bounded(request.data.get('session_id', ''), 240, 'Session ID')
    if session_id and not re.fullmatch(r'[\w.:-]+', session_id):
        raise ArchiveError('Invalid session identifier.')
    if session_id and ChatConversation.objects.filter(service=service, session_id=session_id).exists():
        raise Conflict('This session is already linked to a chat. Open that chat instead.')
    with transaction.atomic():
        row = ChatConversation.objects.create(id=identity, paper_id=paper_id, owner=request.user, service=service,
            branch=branch, title=text_value(request.data.get('title') or 'New conversation', 240), creation_hash=hashed)
        ChatJob.objects.create(id=uuid5(NAMESPACE_URL, 'papertrail-init:'+identity), conversation=row, kind='initialize',
            context={'branch': branch, 'base_commit': head['id'], 'resume_session': session_id}, request_hash=hashed)
    return Response(chat_data(row), status=201)


@api_view(['GET', 'PATCH'])
def chat_view(request, paper_id, chat_id):
    row = conversation(request, paper_id, chat_id)
    expire(row.service)
    if request.method == 'PATCH':
        human_only(request)
        allowed = {'title', 'archived', 'paused', 'client_state'}
        if set(request.data) - allowed:
            raise ArchiveError('Only title, archived, paused and client_state can be updated.')
        updates, state = {}, None
        if 'title' in request.data:
            updates['title'] = text_value(request.data['title'], 240)
        for name in ('archived', 'paused'):
            if name in request.data:
                updates[name] = boolean(request.data[name], name)
        if 'client_state' in request.data:
            state = request.data['client_state']
            if not isinstance(state, dict) or set(state) - {'composer', 'read_id', 'scroll', 'selected_at', 'review_first', 'recent_drafts_collapsed'}:
                raise ArchiveError('Invalid chat display state.')
            if 'composer' in state:
                bounded(state['composer'], 32000, 'Message draft')
            for name in ('read_id', 'scroll', 'selected_at'):
                if name in state and (type(state[name]) not in (int, float) or state[name] < 0 or state[name] > 10**15):
                    raise ArchiveError('Invalid chat position.')
            for name in ('review_first', 'recent_drafts_collapsed'):
                if name in state:
                    boolean(state[name], name)
        # Composer autosave and a collapse click can arrive together. Lock with
        # the first write, then merge into fresh state without a SQLite upgrade.
        with transaction.atomic():
            ChatConversation.objects.filter(pk=row.pk).update(updated_at=timezone.now())
            row.refresh_from_db()
            for name, value in updates.items():
                setattr(row, name, value)
            if state is not None:
                row.client_state = {**row.client_state, **state}
            row.save(update_fields=[*updates, *(['client_state'] if state is not None else []), 'updated_at'])
    result = chat_data(row)
    result['service'] = service_data(row.service)
    result['approvals'] = [approval_data(a) for a in ChatApproval.objects.filter(job__conversation=row,
        status='pending').order_by('created_at')]
    result['jobs'] = [job_data(j) for j in row.jobs.order_by('-created_at')[:20]]
    recent = row.jobs.filter(proposal__isnull=False).exclude(proposal__status='deleted').values(
        'proposal_id', 'proposal__title', 'proposal__branch', 'proposal__status').annotate(
            last_requested_at=Max('created_at')).order_by('-last_requested_at', 'proposal_id')[:3]
    result['recent_drafts'] = [dict(id=str(item['proposal_id']), title=item['proposal__title'],
        branch=item['proposal__branch'], status=item['proposal__status'],
        last_requested_at=item['last_requested_at'].isoformat()) for item in recent]
    return Response(result)


@api_view(['GET', 'POST'])
def messages_view(request, paper_id, chat_id):
    row = conversation(request, paper_id, chat_id)
    if request.method == 'GET':
        rows = row.messages.all()
        try:
            before, after = int(request.query_params.get('before', 0)), int(request.query_params.get('after', 0))
        except ValueError:
            raise ArchiveError('Message cursors must be integers.')
        if before:
            rows = rows.filter(id__lt=before)
        if after:
            rows = rows.filter(id__gt=after)
        rows = list(rows.order_by('id' if after else '-id')[:51])
        more, rows = len(rows) > 50, rows[:50]
        return Response({'items': messages_data(sorted(rows, key=lambda m: m.pk)), 'has_more': more})
    human_only(request)
    identity, hashed = key(request), digest(request)
    old = ChatJob.objects.filter(pk=identity).first()
    if old:
        if old.conversation_id != row.pk:
            raise NotFound()
        if old.request_hash != hashed:
            raise Conflict('Message identifier was reused with different content.')
        return Response(job_data(old), status=201)
    if row.archived or row.paused:
        raise Conflict('Unarchive and resume this chat before sending a message.')
    if not active_chain(row.service.agent) or str(paper_id) not in row.service.agent.paper_ids:
        raise PermissionDenied('This chat agent no longer has access to this paper.')
    body = text_value(request.data.get('body'), 32000)
    context = request.data.get('context', {})
    if not isinstance(context, dict) or set(context) - {'branch', 'base_commit', 'draft_id', 'draft_revision', 'proposal_id', 'attachments'}:
        raise ArchiveError('Invalid message context.')
    attachments = context.get('attachments', [])
    if not isinstance(attachments, list) or len(attachments) > 3:
        raise ArchiveError('Attach up to three text files.')
    for attachment in attachments:
        if not isinstance(attachment, dict) or set(attachment) != {'name', 'text'}:
            raise ArchiveError('Attachments require a filename and text.')
        bounded(attachment['name'], 240, 'Filename', blank=False)
        bounded(attachment['text'], 256000, 'Attachment')
    archive = access(request, paper_id)
    branch = context.get('branch', row.branch)
    head = archive.head(branch)
    base = context.get('base_commit', head['id'])
    if not any(r['id'] == base for r in archive.records()):
        raise ArchiveError('The message refers to an unknown paper commit.')
    context = {**context, 'branch': branch, 'base_commit': base}
    review = boolean(request.data.get('review_first', True), 'review_first')
    review = review or not can_commit_without_review(row.service.agent)
    if context.get('draft_id'):
        draft = get_draft(request, paper_id, uid(context['draft_id']))
        if draft.closed or draft.revision != context.get('draft_revision'):
            raise Conflict('Save the latest editor draft before sending this message.')
        if draft.branch != branch or draft.base_commit != base:
            raise Conflict('Use the branch and base commit of the attached editor draft.')
        context.update(draft_snapshot=copy.deepcopy(draft.payload), draft_kind=draft.kind)
        review = True
    if context.get('proposal_id'):
        from .models import StagingProposal
        proposal = StagingProposal.objects.filter(pk=uid(context['proposal_id']), paper_id=paper_id, owner=request.user).exclude(status='deleted').first()
        if not proposal or proposal.branch != branch:
            raise NotFound('Proposal not found.')
        review = review or proposal.review_required
    with transaction.atomic():
        job = ChatJob.objects.create(id=identity, conversation=row, body=body, context=context,
                                    review_first=review, request_hash=hashed)
        if context.get('proposal_id'):
            job.proposal_id = context['proposal_id']; job.save(update_fields=['proposal'])
        ChatMessage.objects.create(conversation=row, job=job, event_id=identity, role='user', body=body,
                                   metadata={'context': {**{k: v for k, v in context.items() if k not in ('draft_snapshot', 'attachments')},
                                                         'attachments': [{'name': a['name']} for a in attachments]}})
        if row.title == 'New conversation':
            row.title = body[:80]
        row.branch = branch
        row.client_state = {**row.client_state, 'composer': ''}
        row.save()
    return Response(job_data(job), status=201)


@api_view(['POST'])
@serialized_claim
def claim_view(request, service_id):
    service = worker_service(request, service_id)
    expire(service)
    if not live(service) or service.paused or not service.runtime_ready:
        return Response({'job': None})
    token = secrets.token_urlsafe(36)
    with transaction.atomic():
        # Conditional service update serializes claims even on SQLite, where
        # select_for_update alone does not acquire a row lock.
        marker = uuid4()
        if not AgentService.objects.filter(pk=service.pk, instance=service.instance, active_job=None,
                                          paused=False, runtime_ready=True).update(active_job=marker):
            return Response({'job': None})
        jobs = ChatJob.objects.select_related('conversation').filter(conversation__service=service,
            conversation__paused=False, conversation__archived=False, status='queued')
        job = None
        for candidate in jobs[:100]:
            if candidate.kind == 'message' and (not candidate.conversation.session_id or
                    candidate.conversation.jobs.filter(kind='initialize').exclude(status='completed').exists()):
                continue
            try:
                access(request, candidate.conversation.paper_id)
            except (NotFound, PermissionDenied):
                continue
            job = candidate
            break
        # Choose the oldest eligible request across both sources. A steady flow
        # of private-chat work must not starve addressed room/comment requests.
        from .agent_inbox import worker_job
        addressed = worker_job(request, service, before=job.created_at if job else None)
        if addressed:
            job = addressed
        if not job:
            AgentService.objects.filter(pk=service.pk, active_job=marker).update(active_job=None)
            return Response({'job': None})
        job.claim, job.instance = uuid4(), service.instance
        job.status, job.detail = 'running', 'Creating session…' if job.kind == 'initialize' else 'Starting agent…'
        job.lease_until = timezone.now()+timedelta(seconds=LEASE_SECONDS)
        job.token_hash = hashlib.sha256(token.encode()).hexdigest()
        job.attempt += 1
        job.save()
        AgentService.objects.filter(pk=service.pk, active_job=marker).update(active_job=job.pk)
    return Response({'job': {**job_data(job), 'claim': str(job.claim), 'paper_id': str(job.conversation.paper_id),
        'chat_id': str(job.conversation_id), 'session_id': job.conversation.session_id,
        'token': token, 'service_id': str(service.pk)}})


def claimed_job(request, job_id, *, terminal=False):
    agent = own_agent(request)
    job = ChatJob.objects.select_related('conversation__service__agent').filter(pk=job_id,
        conversation__service__agent=agent).first()
    if not job:
        raise NotFound()
    access(request, job.conversation.paper_id)
    if str(job.claim) != request.data.get('claim') or str(job.instance) != request.data.get('instance'):
        raise Conflict('This worker no longer owns the request.')
    if not terminal and (job.status not in ACTIVE or not job.lease_until or job.lease_until <= timezone.now()):
        raise Conflict('The request is no longer running. Do not perform further work.')
    return job


@api_view(['POST'])
def worker_job_view(request, job_id):
    job = claimed_job(request, job_id, terminal=True)
    action = request.data.get('action')
    if action == 'release' and job.status in TERMINAL:
        AgentService.objects.filter(pk=job.conversation.service_id, active_job=job.pk,
                                    instance=job.instance).update(active_job=None)
        return Response(job_data(job))
    if action == 'status':
        approvals = [approval_data(a) for a in job.approvals.filter(claim=job.claim)]
        return Response({'job': job_data(job), 'approvals': approvals})
    event_id = uid(request.data.get('event_id', ''))
    old = ChatMessage.objects.filter(conversation=job.conversation, event_id=event_id).first()
    if old:
        if old.job_id != job.pk:
            raise Conflict('Event identifier belongs to a different request.')
        return Response(job_data(job))
    job = claimed_job(request, job_id)
    if action not in ('progress', 'session', 'complete', 'fail', 'approval'):
        raise ArchiveError('Unknown worker event.')
    if job.kind == 'inbox' and action in ('complete', 'fail'):
        if action == 'complete' and not job.conversation.session_id:
            raise Conflict('Confirm the native agent session before completing the request.')
        from .agent_inbox import worker_result
        worker_result(request,job,request.data.get('body',''),action=='complete')
    now = timezone.now()
    with transaction.atomic():
        # Acquire the write before reading state again; a cancellation racing
        # with a progress/result callback must never be overwritten.
        if not ChatJob.objects.filter(pk=job.pk, claim=job.claim, instance=job.instance,
                status__in=ACTIVE, lease_until__gt=now).update(updated_at=now):
            raise Conflict('The request is no longer running.')
        job.refresh_from_db()
        if action == 'session':
            identity = bounded(request.data.get('session_id'), 240, 'Session ID', blank=False)
            if not re.fullmatch(r'[\w.:-]+', identity):
                raise ArchiveError('Invalid session identifier.')
            row = job.conversation
            if row.session_id and row.session_id != identity:
                raise Conflict('The worker returned a different session for this conversation.')
            if ChatConversation.objects.filter(service=row.service, session_id=identity).exclude(pk=row.pk).exists():
                raise Conflict('Session already belongs to another chat.')
            row.session_id = identity; row.save(update_fields=['session_id', 'updated_at'])
        elif action == 'approval':
            runtime_id = bounded(request.data.get('runtime_id'), 240, 'Approval identifier', blank=False)
            kind = request.data.get('kind', 'permission')
            payload = request.data.get('payload')
            if kind not in ('permission', 'input') or not isinstance(payload, dict) or len(canonical(payload)) > 65536:
                raise ArchiveError('Invalid approval payload.')
            from .approvals import redact
            payload = redact(payload)
            approval, created = ChatApproval.objects.get_or_create(job=job, claim=job.claim, runtime_id=runtime_id,
                defaults={'kind': kind, 'payload': payload, 'expires_at': now+timedelta(minutes=30)})
            if not created and (approval.payload != payload or approval.kind != kind):
                raise Conflict('Approval identifier was reused for a different action.')
            job.status = 'waiting_input' if kind == 'input' else 'waiting_approval'
            job.detail = 'Waiting for your answer' if kind == 'input' else 'Waiting for your approval'
            job.save()
            return Response(approval_data(approval), status=201)
        elif action == 'progress':
            job.detail = bounded(request.data.get('detail', ''), 2000, 'Progress')
            if job.status in ('waiting_approval', 'waiting_input') and not job.approvals.filter(status='pending').exists():
                job.status = 'running'
        else:
            text = bounded(request.data.get('body', ''), 100000, 'Agent response')
            if action == 'complete' and not job.conversation.session_id:
                raise Conflict('Confirm the native agent session before completing initialization.')
            job.status = 'completed' if action == 'complete' else 'failed'
            job.detail = ('Ready' if job.kind == 'initialize' else 'Completed') if action == 'complete' else text[:2000]
            job.token_hash = None
            ChatMessage.objects.create(conversation=job.conversation, job=job, event_id=event_id,
                role='assistant' if action == 'complete' else 'system', body=text or job.detail)
            ChatApproval.objects.filter(job=job, status='pending').update(status='expired')
            AgentService.objects.filter(pk=job.conversation.service_id, active_job=job.pk).update(active_job=None)
            ChatConversation.objects.filter(pk=job.conversation_id).update(updated_at=now)
        job.save()
    return Response(job_data(job))


@api_view(['POST'])
def job_action_view(request, paper_id, chat_id, job_id):
    human_only(request)
    row = conversation(request, paper_id, chat_id)
    with transaction.atomic():
        job = row.jobs.select_for_update().filter(pk=job_id).first()
        if not job:
            raise NotFound()
        action = request.data.get('action')
        if action == 'cancel':
            if job.status not in TERMINAL:
                job.status, job.detail, job.token_hash = 'cancelled', 'Cancelled by you', None
                job.save()
                job.approvals.filter(status='pending').update(status='cancelled')
                # Keep worker slot occupied until its next claim/reconciliation;
                # it must stop the old process before claiming another job.
        elif action == 'retry':
            if job.status not in ('interrupted', 'failed'):
                raise Conflict('Only failed or interrupted work can be resumed.')
            if request.data.get('confirmed') is not True:
                raise ArchiveError('Inspect saved work and confirm before resuming.')
            job.status, job.detail = 'queued', 'Resume requested; inspect existing results before repeating work.'
            job.claim, job.instance, job.token_hash = None, None, None
            job.save()
            AgentService.objects.filter(pk=row.service_id, active_job=job.pk).update(active_job=None)
        else:
            raise ArchiveError('Choose cancel or retry.')
    return Response(job_data(job))


@api_view(['POST'])
def approval_view(request, paper_id, chat_id, approval_id):
    human_only(request)
    row = conversation(request, paper_id, chat_id)
    with transaction.atomic():
        item = ChatApproval.objects.select_related('job').select_for_update().filter(pk=approval_id,
                                                                                 job__conversation=row).first()
        if not item:
            raise NotFound()
        decision = request.data.get('decision')
        if decision not in ('allow', 'deny', 'cancel', 'answer') or (decision == 'answer') != (item.kind == 'input'):
            raise ArchiveError('Choose a supported decision for this request.')
        answer = request.data.get('answer', {}) if decision == 'answer' else {}
        if not isinstance(answer, dict) or len(canonical(answer)) > 16000:
            raise ArchiveError('Invalid answer.')
        if item.status != 'pending':
            if item.status == decision and item.answer == answer:
                return Response(approval_data(item))
            raise Conflict('This approval has already been answered.')
        job = item.job
        if (item.expires_at <= timezone.now() or job.status not in ACTIVE or job.claim != item.claim or
                job.lease_until <= timezone.now()):
            raise Conflict('This permission request expired. A new request is needed.')
        item.status, item.answer, item.decided_at = decision, answer, timezone.now()
        item.save()
        message = input_message(item) if decision == 'answer' else {
            'role': 'system', 'body': f'You chose {decision} for the requested action.'}
        ChatMessage.objects.create(conversation=row, job=job,
            event_id=uuid5(NAMESPACE_URL, 'approval:'+str(item.pk)), **message)
        if decision == 'cancel':
            job.status, job.token_hash, job.detail = 'cancelled', None, 'Cancelled by you'
            job.save()
    return Response(approval_data(item))


def get_draft(request, paper_id, draft_id):
    access(request, paper_id, edit=request.method != 'GET')
    row = EditorDraft.objects.filter(pk=draft_id, paper_id=paper_id, owner=request.user).first()
    if not row:
        raise NotFound('Editor draft not found.')
    if isinstance(request.auth, Agent):
        job = getattr(request, 'chat_job', None)
        if not job or job.context.get('draft_id') != str(row.pk):
            raise PermissionDenied('This agent request is not attached to this editor draft.')
        require(request, 'content', staging=True)
    return row


def draft_data(row):
    last = row.versions.order_by('-revision').first()
    return dict(id=str(row.pk), paper_id=str(row.paper_id), kind=row.kind, target=row.target,
        branch=row.branch, base_commit=row.base_commit, payload=hydrate_buffer(row.pk, row.payload), revision=row.revision,
        closed=row.closed, actor=last.actor if last else {}, updated_at=row.updated_at,
        agent_work_pending=ChatJob.objects.filter(conversation__paper_id=row.paper_id,
            conversation__owner=row.owner, context__draft_id=str(row.pk), status__in=(*ACTIVE, 'queued')).exists())


def hydrate_buffer(draft_id, payload):
    result = copy.deepcopy(payload)
    uploads = result.get('uploads', {})
    for item in EditorDraftUpload.objects.filter(draft_id=draft_id, sha256__in=uploads):
        uploads[item.sha256]['content_base64'] = base64.b64encode(bytes(item.content)).decode('ascii')
    return result


def store_buffer(row, payload):
    """Each upload is retained once per draft, independently of text revisions."""
    result = copy.deepcopy(payload)
    for identity, item in result.get('uploads', {}).items():
        try:
            content = base64.b64decode(item['content_base64'], validate=True)
        except (binascii.Error, ValueError):
            raise ArchiveError('Draft upload must contain valid base64 data.')
        if identity != item['sha256'] or hashlib.sha256(content).hexdigest() != identity:
            raise ArchiveError('Draft upload checksum does not match its contents.')
        EditorDraftUpload.objects.get_or_create(draft=row, sha256=identity, defaults={'content': content})
        item.pop('content_base64')
    return result


def validate_buffer(kind, value):
    if not isinstance(value, dict) or len(canonical(value)) > 16 * 1024 * 1024:
        raise ArchiveError('Draft must be an object no larger than 16 MiB.')
    allowed = {'document', 'description', 'compile_error'} if kind == 'paper' else {'fields', 'evidence', 'scripts', 'uploads'}
    if set(value) - allowed:
        raise ArchiveError('Unexpected editor draft fields.')
    if kind == 'paper':
        doc = value.get('document', {})
        if not isinstance(doc, dict) or set(doc) - {'title', 'format', 'body'} or doc.get('format') not in ('latex', 'markdown'):
            raise ArchiveError('Provide a LaTeX or Markdown document.')
        bounded(doc.get('title', ''), 240, 'Title')
        bounded(doc.get('body', ''), 2 * 1024 * 1024, 'Source')
        bounded(value.get('description', ''), 3000, 'Description')
        bounded(value.get('compile_error', ''), 20000, 'Compile error')
    else:
        if set(value) != {'fields', 'evidence', 'scripts', 'uploads'}:
            raise ArchiveError('Experiment buffers require fields, evidence, scripts and uploads.')
        if not isinstance(value.get('fields', {}), dict) or not isinstance(value.get('evidence', {}), dict):
            raise ArchiveError('Experiment fields and evidence must be objects.')
        if not isinstance(value.get('scripts', []), list) or not isinstance(value.get('uploads', {}), dict):
            raise ArchiveError('Invalid draft evidence uploads.')
        for name, text in value.get('fields', {}).items():
            if name == 'tab_ids':
                if not isinstance(text, list) or any(not isinstance(t, str) for t in text):
                    raise ArchiveError('Invalid experiment sections.')
            elif name not in ('title', 'question', 'summary', 'conclusions', 'metrics', 'note'):
                raise ArchiveError('Unexpected experiment field.')
            else:
                bounded(text, 100000, 'Experiment field')
        validate_evidence_buffer(value)


def validate_evidence_buffer(value):
    """Validate renderable shapes while permitting unfinished titles and recipes."""
    def obj(item, strings=()):
        if not isinstance(item, dict):
            raise ArchiveError('Expected an object in experiment evidence.')
        for field in strings:
            bounded(item.get(field), 12 * 1024 * 1024 if field == 'content_base64' else 200000, 'Evidence '+field)
        return item

    def array(item):
        if not isinstance(item, list) or len(item) > 1000:
            raise ArchiveError('Expected a bounded list in experiment evidence.')
        return item

    def file(item):
        obj(item, ('sha256', 'name', 'media_type'))
        if type(item.get('size')) is not int or item['size'] < 0:
            raise ArchiveError('Invalid evidence file size.')

    evidence = obj(value['evidence'])
    for section in array(evidence.get('subsections')):
        obj(section, ('id', 'title', 'explanation'))
        for chart in array(section.get('charts')):
            obj(chart, ('id', 'title', 'explanation', 'reproduction_id'))
            if chart.get('figure') is not None:
                file(chart['figure'])
        for table in array(section.get('tables', [])):
            obj(table, ('id', 'title', 'explanation', 'reproduction_id'))
            for column in array(table.get('columns')):
                obj(column, ('name', 'unit'))
            for row in array(table.get('rows')):
                for cell in array(row):
                    bounded(cell, 2000, 'Table cell')
            if table.get('source') is not None:
                obj(table['source'], ('name', 'csv', 'kind'))
    for recipe in obj(evidence.get('reproductions')).values():
        obj(recipe, ('title', 'command', 'environment', 'parameters'))
        for item in array(recipe.get('files')):
            file(item)
            if item.get('role') not in ('script', 'input'):
                raise ArchiveError('Invalid reproduction file role.')
        for reference in array(recipe.get('references')):
            obj(reference, ('location', 'sha256', 'description'))
    for script in value['scripts']:
        obj(script, ('name', 'content'))
    for item in value['uploads'].values():
        obj(item, ('sha256', 'content_base64'))


@api_view(['GET', 'POST'])
def drafts_view(request, paper_id):
    archive = access(request, paper_id, edit=True)
    human_only(request)
    if request.method == 'GET':
        rows = EditorDraft.objects.filter(paper_id=paper_id, owner=request.user, closed=False)
        for field in ('kind', 'branch', 'base_commit', 'target'):
            if field in request.query_params:
                rows = rows.filter(**{field: request.query_params[field]})
        return Response({'items': [draft_data(r) for r in rows.order_by('-updated_at')[:20]]})
    identity, hashed = key(request), digest(request)
    old = EditorDraft.objects.filter(pk=identity).first()
    if old:
        old = get_draft(request, paper_id, identity)
        first = old.versions.get(revision=1)
        if first.request_hash != hashed:
            raise Conflict('Draft identifier reused with a different buffer.')
        return Response(draft_data(old), status=201)
    kind = request.data.get('kind')
    if kind not in ('paper', 'experiment'):
        raise ArchiveError('Choose paper or experiment for the editor kind.')
    branch = request.data.get('branch', 'master')
    archive.head(branch)
    base = request.data.get('base_commit')
    if not any(r['id'] == base for r in archive.records()):
        raise ArchiveError('Unknown draft base commit.')
    payload = request.data.get('payload', {})
    validate_buffer(kind, payload)
    with transaction.atomic():
        row = EditorDraft.objects.create(id=identity, paper_id=paper_id, owner=request.user,
            branch=branch, base_commit=base, kind=kind, target=bounded(request.data.get('target', ''), 200, 'Draft target'),
            payload={})
        payload = store_buffer(row, payload)
        row.payload = payload; row.save(update_fields=['payload'])
        EditorDraftRevision.objects.create(draft=row, revision=1, payload=payload, actor=dict(attribution(request)),
                                          request_id=identity, request_hash=hashed)
    return Response(draft_data(row), status=201)


@api_view(['GET', 'PATCH'])
def draft_view(request, paper_id, draft_id):
    row = get_draft(request, paper_id, draft_id)
    if request.method == 'GET':
        if request.query_params.get('after_revision') == str(row.revision):
            return Response({'unchanged': True, 'revision': row.revision, 'closed': row.closed})
        result = draft_data(row)
        if request.query_params.get('history') == '1':
            result['versions'] = [{'revision': v.revision, 'actor': v.actor, 'created_at': v.created_at,
                                   'payload': hydrate_buffer(row.pk, v.payload)} for v in row.versions.order_by('-revision')[:10]]
        return Response(result)
    identity, hashed = key(request), digest(request)
    # SQLite may reject a read-to-write transaction upgrade immediately while a
    # heartbeat or another editor saves. Retry the rolled-back DB-only operation,
    # retaining its idempotency key and expected revision on every attempt.
    for attempt in range(3):
        try:
            return _save_editor_draft(request, paper_id, draft_id, identity, hashed)
        except OperationalError as error:
            code = getattr(error.__cause__, 'sqlite_errorcode', 0) & 0xff
            if connection.vendor != 'sqlite' or code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            if attempt == 2:
                raise Conflict('The draft is busy with another save. Your changes were not applied; retry after checking its latest revision.') from error
            time.sleep(.05 * (attempt + 1))


def _save_editor_draft(request, paper_id, draft_id, identity, hashed):
    row = get_draft(request, paper_id, draft_id)
    with transaction.atomic():
        old = row.versions.filter(request_id=identity).first()
        if old:
            if old.request_hash != hashed:
                raise Conflict('Draft save identifier reused with a different update.')
            return Response(draft_data(row))
        if row.closed:
            raise Conflict('This editor draft has been closed.')
        expected = request.data.get('expected_revision')
        if type(expected) is not int or row.revision != expected:
            raise Conflict('The draft changed. Compare the latest version before saving.')
        closed = boolean(request.data.get('closed', False), 'closed')
        if closed:
            human_only(request)
        payload = request.data.get('payload', hydrate_buffer(row.pk, row.payload))
        validate_buffer(row.kind, payload)
        payload = store_buffer(row, payload)
        changed = EditorDraft.objects.filter(pk=row.pk, revision=expected, closed=False).update(
            revision=expected+1, payload=payload, closed=closed, updated_at=timezone.now())
        if not changed:
            raise Conflict('The draft changed while saving. Your changes have not overwritten it.')
        EditorDraftRevision.objects.create(draft=row, revision=expected+1, payload=payload,
            actor=dict(attribution(request)), request_id=identity, request_hash=hashed)
    row.refresh_from_db()
    return Response(draft_data(row))
