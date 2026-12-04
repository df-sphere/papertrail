import hashlib
import base64
import json
import logging
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.http import JsonResponse, FileResponse, Http404, HttpResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_POST
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, NotFound
from rest_framework.views import exception_handler as drf_exception_handler
from .archive import Archive, ArchiveError, Conflict, initial_state, immutable_write, fingerprint, uid, text_value, branch_name, branch_heads, ancestors
from .merging import MergeReview
from .editing import base_record, commit_edit, document, render_pdf
from .auth import attribution, issue_agent
from .models import Paper, Membership, Agent, LoginAttempt, PaperUpstream

logger = logging.getLogger(__name__)


def exception_handler(error, context):
    from .conflicts import PendingConflict
    if isinstance(error, PendingConflict):
        return Response({'detail': str(error), 'conflict_review': error.review_id,
                         'review_url': error.review_url}, status=409)
    if isinstance(error, ArchiveError):
        return Response({'detail': str(error)}, status=error.status)
    if isinstance(error, ValidationError):
        return Response({'detail': ' '.join(error.messages)}, status=400)
    return drf_exception_handler(error, context)


def human_only(request, capability=None):
    if isinstance(request.auth, Agent):
        if capability is None:
            raise PermissionDenied('This operation requires a human account')
        from .agent_permissions import require
        require(request, capability)


def require_root(request, capability='papers'):
    if request.user.username != 'root' or not request.user.is_superuser:
        raise PermissionDenied('This operation requires the root account or its authorized agent')
    from .agent_permissions import require
    require(request, capability)


def protect_branch(request, branch, archive=None, content=True):
    if content:
        from .agent_permissions import require
        require(request, 'content')
        require(request, 'publish')
    branch = branch_name(branch)
    if branch == 'master':
        from .branch_policy import can_write_master
        if not can_write_master(attribution(request)):
            raise PermissionDenied('Only root and root\'s authorized agents can publish content on master.')
    elif archive is not None and content:
        from .branch_policy import require_working_creator
        require_working_creator(archive.records(), branch, attribution(request))
    return branch


def access(request, paper_id, edit=False, owner=False):
    paper_id = uid(paper_id)
    registration = PaperUpstream.objects.filter(paper_id=paper_id).first()
    if registration and registration.removed_at:
        raise NotFound('Paper not found')
    request._unclaimed_branches = registration.imported_branches if registration else ()
    membership = Membership.objects.filter(paper_id=paper_id, user=request.user).first()
    if not membership:
        raise NotFound('Paper not found')
    request._paper_editor = membership.role in ('owner', 'editor')
    if isinstance(request.auth, Agent) and paper_id not in request.auth.paper_ids:
        raise NotFound('Paper not found')
    if edit and membership.role not in ('owner', 'editor'):
        raise PermissionDenied('Editing requires an editor or owner role')
    if owner:
        if membership.role != 'owner':
            raise PermissionDenied('Only a paper owner can manage membership')
        from .agent_permissions import require
        require(request, 'collaborators')
    archive = Archive(paper_id)
    archive.database_discussions = True
    return archive


def index_record(record):
    from .paper_identity import paper_number
    paper_number(record['paper_id'])
    if record['branch'] != 'master':
        return
    Paper.objects.update_or_create(id=record['paper_id'], defaults={'title': record['state']['title'], 'head': record['id']})


def accept_record(record):
    # The immutable record is authoritative even if this disposable index fails.
    try:
        index_record(record)
    except Exception:
        logger.exception('Disposable index update failed for accepted commit %s', record['id'])
    try:
        from .upstream import enqueue
        enqueue(record)
    except Exception:
        # The accepted immutable commit must never become a failed save because
        # of an outgoing push. The periodic scan also catches unqueued advances.
        logger.exception('Upstream queue update failed for accepted commit %s', record['id'])
    return record


def envelope(request):
    return request.data.get('expected_head'), request.headers.get('Idempotency-Key', ''), text_value(request.data.get('note'), 1000)


def demo_credentials(request):
    """Explicit loopback preview convenience; never expose other fixture secrets."""
    if not settings.DEBUG or not settings.DEMO_LOGIN or request.user.is_authenticated:
        return None
    if request.META.get('REMOTE_ADDR') not in ('127.0.0.1', '::1'):
        return None
    try:
        fixture = json.loads((settings.RUNTIME / 'demo-access.json').read_text())
        password = fixture['alice']
        user = get_user_model().objects.filter(username='alice', is_active=True, is_superuser=False).first()
        if isinstance(password, str) and user and user.check_password(password):
            return {'username': 'alice', 'password': password}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


@ensure_csrf_cookie
@api_view(['GET'])
@permission_classes([AllowAny])
def session_view(request):
    return Response({'user': {'username': request.user.username, 'name': request.user.get_full_name(), 'label': request.user.get_full_name() or request.user.username, 'root': request.user.username == 'root' and request.user.is_superuser} if request.user.is_authenticated else None, 'csrf': get_token(request), 'local_preview': settings.DEBUG, 'demo_login': demo_credentials(request)})


@require_POST
@csrf_protect
def login_view(request):
    try:
        body = json.loads(request.body)
        username, password = body.get('username', ''), body.get('password', '')
        if (not isinstance(username, str) or not isinstance(password, str)
                or not username or len(username) > 150 or len(password) > 1000):
            raise ValueError()
    except (ValueError, AttributeError):
        return JsonResponse({'detail': 'Invalid login request'}, status=400)
    from .login_security import login_attempt
    user, retry_after = login_attempt(request, username, password)
    if retry_after is not None:
        return JsonResponse({'detail': 'Too many attempts. Try again later.'}, status=429,
                            headers={'Retry-After': str(retry_after)})
    if not user:
        return JsonResponse({'detail': 'Invalid username or password'}, status=401)
    login(request, user)
    return JsonResponse({'username': user.username})


@api_view(['POST'])
def logout_view(request):
    human_only(request)
    logout(request)
    return Response({'ok': True})


@api_view(['PATCH'])
@transaction.atomic
def account_view(request):
    human_only(request, 'account')
    user = request.user
    current_password = request.data.get('current_password', '')
    if (not isinstance(current_password, str) or len(current_password) > 1000
            or not user.check_password(current_password)):
        raise PermissionDenied('Current password required')
    password = request.data.get('password')
    if password is not None and password != '':
        if not isinstance(password, str) or len(password) > 1000:
            raise ArchiveError('Passwords must be text of at most 1000 characters.')
        validate_password(password, user)
        user.set_password(password)
        Agent.objects.filter(owner=user, active=True).update(active=False, revoked_at=timezone.now())
    if 'name' in request.data:
        user.first_name = text_value(request.data['name'], 80)
        user.last_name = ''
    user.save()
    update_session_auth_hash(request, user)
    return Response({'ok': True})


@api_view(['GET', 'PATCH', 'POST'])
def preferences_view(request):
    from .preferences import read_preferences, save_preferences
    human_only(request, 'account')
    values = (read_preferences(request.user) if request.method == 'GET' else
              save_preferences(request.user, request.data, import_only=request.method == 'POST'))
    return Response(values, headers={'Cache-Control': 'no-store'})


@api_view(['GET', 'POST'])
def ssh_keys_view(request):
    require_root(request, 'repositories')
    from .models import RepositorySSHKey
    from .ssh_keys import generate_key, public_metadata
    if request.method == 'POST':
        if set(request.data) != {'git_url'}:
            raise ArchiveError('Provide only the repository git_url to generate its SSH key.')
        return Response(public_metadata(generate_key(request.data['git_url'])), status=201)
    return Response([public_metadata(key) for key in RepositorySSHKey.objects.order_by('created_at')])


@api_view(['POST'])
def repository_connection_view(request):
    require_root(request, 'repositories')
    from .ssh_keys import test_connection
    if set(request.data) - {'git_url', 'ssh_key_id'}:
        raise ArchiveError('Provide the repository git_url and optional ssh_key_id.')
    return Response(test_connection(request.data.get('git_url'), request.data.get('ssh_key_id')))


@api_view(['GET', 'POST'])
def agents_view(request):
    human_only(request, 'agents')
    if request.method == 'POST':
        if set(request.data) - {'name', 'paper_ids', 'never_expires'}:
            raise ArchiveError('Provide name, paper_ids and optional never_expires only.')
        never_expires = request.data.get('never_expires', False)
        if not isinstance(never_expires, bool):
            raise ArchiveError('never_expires must be true or false.')
        name = text_value(request.data.get('name'), 80)
        if any(x in name for x in ('\n', '\r', '<', '>')):
            raise ArchiveError('Invalid agent name')
        papers = request.data.get('paper_ids')
        if not isinstance(papers, list) or not papers:
            raise ArchiveError('Select at least one paper')
        papers = sorted({uid(p) for p in papers})
        for p in papers:
            access(request, p)
        agent, token = issue_agent(request.user, name, papers, never_expires=never_expires)
        if isinstance(request.auth, Agent):
            from .agent_permissions import effective
            agent.parent = request.auth
            agent.permissions = {**effective(request.auth), 'agents': 'disabled'}
            if request.auth.expires_at and (agent.expires_at is None or agent.expires_at > request.auth.expires_at):
                agent.expires_at = request.auth.expires_at
            agent.save()
        return Response({'id': str(agent.id), 'name': name, 'token': token, 'expires_at': agent.expires_at},
                        status=201, headers={'Cache-Control': 'private, no-store'})
    owned = Agent.objects.filter(owner=request.user)
    fields = ('id', 'name', 'active', 'expires_at', 'revoked_at', 'paper_ids')
    # Old revoked tokens have no recorded revocation date. Keep them, but never
    # invent dates; newer dated revocations sort first, legacy ties by stable ID.
    revoked = owned.filter(active=False).order_by(F('revoked_at').desc(nulls_last=True), 'id').values('id')[:3]
    # One database snapshot prevents duplicates when another session revokes a
    # token while this list is being read.
    rows = owned.filter(Q(active=True) | Q(pk__in=revoked)).order_by('-active', F('revoked_at').desc(nulls_last=True), 'id')
    return Response(list(rows.values(*fields)), headers={'Cache-Control': 'private, no-store'})


@api_view(['POST'])
def revoke_agent(request, agent_id):
    human_only(request, 'agents')
    owned = Agent.objects.filter(id=agent_id, owner=request.user)
    if not owned.exists():
        raise NotFound()
    owned.filter(active=True).update(active=False, revoked_at=timezone.now())
    return Response({'ok': True})


@api_view(['GET', 'POST'])
def users_view(request):
    """Provision an ordinary account, bounded by root's delegated authority."""
    require_root(request, 'collaborators' if request.method == 'GET' else 'users')
    if request.method == 'GET':
        users = get_user_model().objects.filter(is_active=True).order_by('username', 'id')
        return Response([{'id': str(user.pk), 'username': user.username, 'name': user.get_full_name()}
                         for user in users.only('id', 'username', 'first_name', 'last_name')],
                        headers={'Cache-Control': 'private, no-store'})
    if set(request.data) - {'username', 'name', 'password'}:
        raise ArchiveError('Provide username, name and password only.')
    username = text_value(request.data.get('username'), 150)
    name = request.data.get('name', '')
    if name != '':
        name = text_value(name, 80)
    password = request.data.get('password')
    if not isinstance(password, str) or len(password) > 1000:
        raise ArchiveError('Provide an initial password of at most 1000 characters.')
    user = get_user_model()(username=username, first_name=name, is_staff=False, is_superuser=False)
    # Model validation checks the username format and existing accounts. No role,
    # paper membership or privilege may be supplied by this endpoint.
    user.full_clean(exclude=['password'])
    validate_password(password, user)
    user.set_password(password)
    try:
        with transaction.atomic():
            user.save(force_insert=True)
    except IntegrityError:
        raise ArchiveError('That username already exists.')
    return Response({'id': str(user.pk), 'username': user.username, 'name': user.get_full_name()},
                    status=201, headers={'Cache-Control': 'private, no-store'})


@api_view(['POST'])
def remove_user_view(request, user_id):
    require_root(request, 'users')
    from .account_control import confirmed, remove_user
    confirmed(request.data, {'confirmed'})
    return Response(remove_user(user_id), headers={'Cache-Control': 'private, no-store'})


@api_view(['GET', 'POST'])
def papers_view(request):
    from .paper_identity import paper_number, pdf_filename
    if request.method == 'POST':
        require_root(request)
        from .papers import add_paper
        record = add_paper(request.user, attribution(request), request.data, request.headers.get('Idempotency-Key', ''))
        return Response(accept_record(record), status=201)
    papers = []
    removed = PaperUpstream.objects.filter(removed_at__isnull=False).values('paper_id')
    for membership in Membership.objects.filter(user=request.user).exclude(paper_id__in=removed):
        if isinstance(request.auth, Agent) and str(membership.paper_id) not in request.auth.paper_ids:
            continue
        archive = Archive(membership.paper_id)
        if not (archive.path / 'commits').exists():
            continue
        head = archive.head()
        item = {'id': head['paper_id'], 'title': head['state']['title'], 'head': head['id'], 'synthetic': head['state']['synthetic'], 'role': membership.role}
        item['number'] = paper_number(membership.paper_id)
        item['download_name'] = pdf_filename(item['number'], item['title'])
        if attribution(request).get('deletion_admin'):
            config = PaperUpstream.objects.filter(paper_id=membership.paper_id).first()
            item['git_url'] = config.git_url if config else ''
            item['ssh_key_id'] = str(config.ssh_key_id) if config and config.ssh_key_id else None
        papers.append(item)
    return Response(papers)


@api_view(['GET', 'DELETE'])
def paper_view(request, paper_id):
    if request.method == 'DELETE':
        require_root(request)
    archive = access(request, paper_id)
    if request.method == 'DELETE':
        from .papers import remove_paper
        remove_paper(paper_id)
        return Response(status=204)
    records = archive.records()
    branch = branch_name(request.query_params.get('branch', 'master'), internal=True)
    head = archive.head(branch, records)
    reachable = ancestors(records, head['id'])
    commit = request.query_params.get('commit')
    record = next((r for r in records if r['id'] == commit and commit in reachable), None) if commit else head
    if not record:
        raise NotFound('Commit not found')
    return Response({**record, 'current_head': head['id'], 'current_branch': branch, 'branch_history': sorted(reachable)})


@api_view(['GET'])
def history_view(request, paper_id):
    archive = access(request, paper_id)
    records = archive.records()
    try:
        after = max(0, int(request.query_params.get('after', 0)))
    except ValueError:
        raise ArchiveError('Invalid history cursor')
    eligible = records
    if request.query_params.get('branch'):
        reachable = ancestors(records, archive.head(request.query_params['branch'], records)['id'])
        eligible = [r for r in records if r['id'] in reachable]
    selected = [r for r in eligible if r['sequence'] > after][:100]
    return Response({'items': [{k: v for k, v in r.items() if k not in ('state', 'request_hash', 'request_id')} for r in selected], 'next': selected[-1]['sequence'] if selected and any(r['sequence'] > selected[-1]['sequence'] for r in eligible) else None})


@api_view(['GET'])
def compare_view(request, paper_id):
    from .comparing import compare_records
    archive = access(request, paper_id)
    records = archive.records()
    by_id = {r['id']: r for r in records}
    before, after = (by_id.get(request.query_params.get(side)) for side in ('from', 'to'))
    if not before or not after:
        raise NotFound('Select two retained commits from this paper')
    response = Response(compare_records(archive, records, before, after))
    response['Cache-Control'] = 'private, no-store'
    return response


@api_view(['GET', 'POST'])
def branches_view(request, paper_id):
    archive = access(request, paper_id, edit=request.method == 'POST')
    if request.method == 'POST':
        from .agent_permissions import require
        require(request, 'branches')
        expected, key, note = envelope(request)
        return Response(accept_record(archive.fork(request.data.get('name'), request.data.get('base_commit'), request.data.get('from_branch', 'master'), expected, attribution(request), note, key)), status=201)
    from .branch_policy import branch_creator, can_edit_branch
    records = archive.records()
    editor = Membership.objects.filter(paper_id=paper_id, user=request.user, role__in=('owner', 'editor')).exists()
    from .upstream import branch_statuses
    synchronization = branch_statuses(archive, records)
    return Response([{'name': name, 'head': head['id'], 'sequence': head['sequence'], 'review': name.startswith('review/'),
                      'creator': branch_creator(records, name), 'can_edit': editor and can_edit_branch(records, name, attribution(request)),
                      'sync': synchronization[name]}
                     for name, head in branch_heads(records).items()])


@api_view(['GET'])
def upstream_view(request, paper_id):
    require_root(request, 'repositories')
    access(request, paper_id)
    from .upstream import configuration
    return Response(configuration(paper_id))


@api_view(['GET', 'POST'])
def merges_view(request, paper_id):
    archive = access(request, paper_id, edit=request.method == 'POST')
    reviews = MergeReview(archive)
    if request.method == 'GET':
        return Response(reviews.list())
    from .agent_permissions import require
    require(request, 'branches')
    result = reviews.create(request.data.get('source_branch'), request.data.get('target_branch', 'master'), request.data.get('source_head'), request.data.get('target_head'), attribution(request), text_value(request.data.get('note'), 1000), request.headers.get('Idempotency-Key', ''))
    return Response(accept_record(result), status=201)


@api_view(['GET', 'POST'])
def merge_view(request, paper_id, proposal_id):
    action = request.data.get('action') if request.method == 'POST' else None
    archive = access(request, paper_id, edit=request.method == 'POST' and action != 'comment')
    if action == 'complete':
        from .agent_permissions import require
        require(request, 'merges')
        require(request, 'content')
        require(request, 'publish')
    reviews = MergeReview(archive)
    if request.method == 'GET':
        return Response(reviews.detail(proposal_id))
    from .agent_permissions import require
    if action != 'complete':
        require(request, 'comments' if action == 'comment' else 'branches')
        if action == 'resolve' and isinstance(request.auth, Agent):
            require(request, 'conflicts')
    if isinstance(request.auth, Agent) and action in ('resolve', 'complete'):
        # Merge permission must not bypass a separately disabled deletion grant,
        # including when another reviewer already saved the deletion choice.
        conflicts = reviews.detail(proposal_id)['conflicts']
        payload = request.data.get('payload') or {}
        if not isinstance(payload, dict):
            raise ArchiveError('Expected a structured review payload')
        chosen = payload.get('conflict_id')
        if any(c['root_required'] and (action == 'complete' or c['id'] == chosen) for c in conflicts):
            require_root(request, 'deletions')
    actor, note, key = attribution(request), text_value(request.data.get('note'), 1000), request.headers.get('Idempotency-Key', '')
    if action == 'comment':
        from .discussions import write, read
        review_branch = 'review/' + str(proposal_id)
        payload = request.data.get('payload', {})
        if not isinstance(payload, dict):
            raise ArchiveError('Expected a structured review payload')
        if not request.data.get('expected_review'):
            raise ArchiveError('Provide the review commit being discussed.')
        body = payload.get('body')
        event = write(archive, review_branch, request.data.get('expected_review'),
                      {'type':'comment', 'body':body, 'target':{'kind':'review','id':str(proposal_id)}}, actor, key)
        return Response({'event': event, 'discussion': read(archive, review_branch)})
    if action == 'complete':
        result = reviews.complete(proposal_id, request.data.get('expected_review'), request.data.get('expected_source'), request.data.get('expected_target'), request.data.get('confirm_review'), actor, note, key)
    else:
        payload = request.data.get('payload', {})
        if not isinstance(payload, dict):
            raise ArchiveError('Expected a structured review payload')
        result = reviews.update(proposal_id, request.data.get('expected_review'), action, payload, actor, note, key)
    return Response(accept_record(result))


@api_view(['POST'])
def change_view(request, paper_id):
    command = request.data.get('command')
    if not isinstance(command, dict):
        raise ArchiveError('Expected a structured command')
    # Binary publication can only enter through the validated upload endpoint.
    if command.get('type') in ('manuscript', 'create'):
        raise ArchiveError('Use the manuscript upload or paper creation endpoint')
    from .branch_policy import is_discussion_change
    if is_discussion_change(command):
        return discussion_write_response(request, paper_id, command, request.data.get('expected_head'))
    archive = access(request, paper_id, edit=True)
    if command.get('type') == 'delete':
        require_root(request, 'deletions')
    branch = protect_branch(request, request.data.get('branch', 'master'), archive, content=not is_discussion_change(command))
    expected, request_id, note = envelope(request)
    from .comments import resolve_recipient
    record = archive.publish(expected, request_id, attribution(request), note, command, branch=branch,
                             resolve_comment_recipient=lambda value: resolve_recipient(paper_id, value))
    return Response(accept_record(record))


def discussion_write_response(request, paper_id, command, commit):
    from .agent_permissions import require
    require(request, 'comments')
    if isinstance(command, dict) and command.get('type') == 'delete':
        require_root(request, 'deletions')
    from .discussions import read, write
    archive = access(request, paper_id)
    branch = request.data.get('branch', 'master')
    if not commit:
        raise ArchiveError('Provide the commit being reviewed.')
    event = write(archive, branch, commit, command, attribution(request), request.headers.get('Idempotency-Key', ''))
    return Response({'event': event, 'discussion': read(archive, branch, commit, viewer=request.user)})


@api_view(['GET', 'POST'])
def discussions_view(request, paper_id):
    if request.method == 'POST':
        return discussion_write_response(request, paper_id, request.data.get('command'), request.data.get('commit_id'))
    from .discussions import read
    result = read(access(request, paper_id), request.query_params.get('branch', 'master'), request.query_params.get('commit'), viewer=request.user)
    return Response(result, headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
def conflict_inbox_view(request):
    """Pending decisions belonging to this human across their accessible papers."""
    from .conflicts import describe, can_resolve
    from .models import ContentConflict
    human_only(request, 'conflicts')
    removed = PaperUpstream.objects.filter(removed_at__isnull=False).values('paper_id')
    memberships = Membership.objects.filter(user=request.user, role__in=('owner', 'editor')).exclude(paper_id__in=removed)
    # Snapshot reviews before archives, as in the paper-specific list. Read each
    # archive once; never return another owner's drafts or revoked memberships.
    rows = list(ContentConflict.objects.filter(status='pending', owner_id=str(request.user.pk),
                paper_id__in=memberships.values('paper_id')))
    archives, items = {}, []
    for row in rows:
        if row.paper_id not in archives:
            try:
                archive = access(request, row.paper_id, edit=True)
            except (NotFound, PermissionDenied):
                archives[row.paper_id] = None
                continue
            records = archive.records()
            archives[row.paper_id] = archive, records, attribution(request)
        context = archives[row.paper_id]
        if context is None:
            continue
        archive, records, actor = context
        if can_resolve(archive, records, row, actor):
            item = describe(archive, row, actor, detail=False, records=records)
            item['paper_title'] = archive.head('master', records)['state']['title']
            items.append(item)
    return Response({'count': len(items), 'items': items}, headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
def conflicts_view(request, paper_id):
    from .conflicts import describe
    from .models import ContentConflict
    archive=access(request,paper_id)
    rows=ContentConflict.objects.filter(paper_id=paper_id,status='pending')
    branch=request.query_params.get('branch')
    if branch: rows=rows.filter(branch=branch_name(branch, internal=True))
    # Every returned review must refer to already-published content. Snapshot
    # reviews first so a concurrent new review cannot reference a newer commit
    # missing from an earlier archive snapshot.
    rows=list(rows)
    records=archive.records()
    return Response([describe(archive,row,attribution(request),detail=False,records=records) for row in rows],
                    headers={'Cache-Control':'private, no-store'})


@api_view(['GET','POST'])
def conflict_view(request,paper_id,review_id):
    from .conflicts import describe,get_review,update
    archive=access(request,paper_id,edit=request.method=='POST')
    if request.method=='GET':
        return Response(describe(archive,get_review(archive,review_id),attribution(request)),headers={'Cache-Control':'private, no-store'})
    from .agent_permissions import require
    require(request, 'conflicts')
    require(request, 'content')
    if request.data.get('action') == 'complete':
        require(request, 'publish')
    result,record=update(archive,review_id,attribution(request),request.data,request.headers.get('Idempotency-Key',''))
    if record: accept_record(record)
    return Response(result)


@api_view(['POST'])
def conflict_preview_view(request,paper_id,review_id):
    from .conflicts import describe,get_review,assembled
    archive=access(request,paper_id)
    detail=describe(archive,get_review(archive,review_id),attribution(request))
    if detail['revision']!=request.data.get('expected_revision') or detail['stale']:
        raise Conflict('The review changed. Reload its latest comparison before previewing.')
    if detail['remaining']: raise ArchiveError('Resolve every conflict before compiling the final preview.')
    _,pdf=assembled(archive,detail['state'],detail['target_commit'])
    if pdf is None: raise ArchiveError('This paper has no manuscript to preview.')
    return Response({'pdf_base64':base64.b64encode(pdf).decode(),'revision':detail['revision']},headers={'Cache-Control':'private, no-store'})


@api_view(['GET'])
def conflict_artifact_view(request,paper_id,review_id,digest):
    from .conflicts import get_review,file_name
    from django.utils.http import content_disposition_header
    archive=access(request,paper_id)
    review=get_review(archive,review_id)
    artifact=review.incoming_state['artifacts'].get(digest)
    if not artifact: raise NotFound('File is not part of this saved submission.')
    from .evidence import FIGURE_TYPES
    response=HttpResponse(archive.artifact(digest,artifact['size']),content_type=artifact['media_type'])
    disposition='inline' if artifact['media_type'] in FIGURE_TYPES and request.query_params.get('download') != '1' else 'attachment'
    from .paper_identity import manuscript_filename
    name = file_name(review.incoming_state,digest) if artifact.get('kind') == 'experiment-file' else manuscript_filename(paper_id, review.incoming_state, artifact, request.query_params.get("name"))
    response['Content-Disposition']=content_disposition_header(disposition=='attachment', name)
    response['X-Content-Type-Options']='nosniff'
    response['Cache-Control']='private, no-store'
    return response


@api_view(['POST'])
def manuscript_view(request, paper_id):
    archive = access(request, paper_id, edit=True)
    branch = protect_branch(request, request.data.get('branch', 'master'), archive)
    upload = request.FILES.get('file')
    if upload is None and 'pdf_base64' in request.data:
        from .editing import pdf_upload
        from django.core.files.uploadedfile import SimpleUploadedFile
        data, artifact = pdf_upload(request.data['pdf_base64'], request.data.get('name', 'paper.pdf'))
        upload = SimpleUploadedFile(artifact['name'], data, content_type='application/pdf')
    if not upload or upload.size > 12 * 1024 * 1024:
        raise ArchiveError('Upload a PDF no larger than 12 MB')
    data = upload.read()
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
        raise ArchiveError('Invalid PDF header or trailer')
    digest = fingerprint(data)
    artifact = {'sha256': digest, 'size': len(data), 'name': Path(upload.name).name[:200], 'media_type': 'application/pdf'}
    expected, request_id, note = envelope(request)
    uid(request_id)
    immutable_write(archive.path / 'artifacts' / digest, data)
    return Response(accept_record(archive.publish(expected, request_id, attribution(request), note, {'type': 'manuscript', 'artifact': artifact}, branch=branch)))


@api_view(['POST'])
def experiment_view(request, paper_id):
    from .evidence import commit_experiment
    archive = access(request, paper_id, edit=True)
    branch = protect_branch(request, request.data.get('branch', 'master'), archive)
    expected, request_id, note = envelope(request)
    record = commit_experiment(archive, branch, expected, attribution(request), note, request_id,
                               request.data.get('experiment'), request.data.get('uploads', []))
    return Response(accept_record(record))


@api_view(['GET'])
def artifact_view(request, paper_id, digest):
    from django.utils.http import content_disposition_header
    from .paper_identity import manuscript_filename
    archive = access(request, paper_id)
    source = next((r['state'] for r in archive.records() if digest in r['state']['artifacts']), None)
    if source is None:
        raise NotFound('Artifact is not published')
    artifact = source['artifacts'][digest]
    if artifact.get('kind') == 'experiment-file':
        from .evidence import FIGURE_TYPES, filename
        name = filename(request.query_params.get('name', artifact['name']))
        content_type = artifact['media_type']
        disposition = 'attachment' if request.query_params.get('download') == '1' or content_type not in FIGURE_TYPES else 'inline'
    else:
        name, content_type = manuscript_filename(paper_id, source, artifact, request.query_params.get("name")), 'application/pdf'
        disposition = 'attachment' if request.query_params.get('download') == '1' else 'inline'
    response = HttpResponse(archive.artifact(digest), content_type=content_type)
    response['Content-Disposition'] = content_disposition_header(disposition == 'attachment', name)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response


@api_view(['POST'])
def edit_preview_view(request, paper_id):
    from .agent_permissions import require
    require(request, 'content', staging=True)
    archive = access(request, paper_id, edit=True)
    branch = branch_name(request.data.get('branch', 'master'))
    _, base = base_record(archive, archive.records(), branch, request.data.get('expected_head'))
    source = document(request.data.get('document'))
    data = render_pdf(source, base['state']['synthetic'])
    if request.data.get('include_source_map') is True:
        from .latex import compile_latex
        mapping = compile_latex(source['title'], source['body'])[2] if source['format'] == 'latex' else []
        response = Response({'pdf_base64': base64.b64encode(data).decode('ascii'), 'source_map': mapping, 'pdf_sha256': fingerprint(data)})
    else:
        response = HttpResponse(data, content_type='application/pdf')
    response['Cache-Control'] = 'private, no-store'
    return response


@api_view(['POST'])
def edit_paper_view(request, paper_id):
    from .agent_permissions import require
    require(request, 'content')
    require(request, 'publish')
    archive = access(request, paper_id, edit=True)
    branch = branch_name(request.data.get('branch', 'master'))
    new_branch = request.data.get('new_branch')
    if new_branch is not None:
        require(request, 'branches')
    if new_branch is None:
        protect_branch(request, branch, archive)
    elif branch_name(new_branch) == 'master':
        protect_branch(request, new_branch, archive)
    expected, key, note = envelope(request)
    result = commit_edit(archive, branch, expected, new_branch, request.data.get('document'), request.data.get('description', ''), attribution(request), note, key)
    return Response(accept_record(result))


@api_view(['GET', 'POST'])
def members_view(request, paper_id):
    if request.method == 'POST':
        require_root(request, 'collaborators')
    access(request, paper_id, owner=True)
    if request.method == 'POST':
        role = request.data.get('role')
        if role not in ('editor', 'reviewer'):
            raise ArchiveError('Choose editor or reviewer')
        username = text_value(request.data.get('username'), 150)
        with transaction.atomic():
            # Share the account row lock with removals. A concurrent grant must
            # never leave an inactive account with a new membership.
            users = get_user_model().objects.filter(username=username, is_active=True)
            if not users.update(is_active=F('is_active')):
                raise ArchiveError('Account does not exist; provisioning is administrator-managed')
            user = users.get()
            old = Membership.objects.filter(paper_id=paper_id, user=user).first()
            if old and old.role == 'owner':
                raise ArchiveError('Owner membership cannot be replaced')
            Membership.objects.update_or_create(paper_id=paper_id, user=user, defaults={'role': role})
    return Response(list(Membership.objects.filter(paper_id=paper_id).values('user__username', 'role')))


@api_view(['GET'])
def participants_view(request, paper_id):
    access(request, paper_id)
    from .comments import participants
    return Response(participants(paper_id))


@api_view(['POST'])
def remove_member_view(request, paper_id):
    require_root(request, 'collaborators')
    access(request, paper_id, owner=True)
    from .account_control import confirmed, remove_member
    confirmed(request.data, {'username', 'confirmed'})
    remove_member(paper_id, request.data['username'])
    return Response(list(Membership.objects.filter(paper_id=paper_id).values('user__username', 'role')))


@api_view(['GET'])
def export_view(request, paper_id):
    from .discussions import export
    archive = access(request, paper_id)
    bundle = archive.export()
    bundle['discussions'] = export(archive, bundle['records'])
    response = Response(bundle)
    response['Content-Disposition'] = f'attachment; filename="paper-{paper_id}.json"'
    return response


@api_view(['GET'])
def schema_view(request):
    from .mcp_discovery import describe
    return Response(describe(request.query_params, request.build_absolute_uri('/').rstrip('/')),
                    headers={'Cache-Control': 'private, no-store'})


def mcp_requires_asgi(request):
    from django.http import JsonResponse
    return JsonResponse({'detail': 'Start the service with ./run.sh -start (ASGI); Django runserver does not serve HTTP MCP.'}, status=503)


def frontend(request):
    dist = Path(settings.FRONTEND_ROOT or settings.BASE_DIR / 'frontend' / 'dist').resolve()
    name = request.path.lstrip('/')
    target = (dist / name).resolve()
    if not target.is_relative_to(dist):
        raise Http404()
    if name.startswith('assets/'):
        if not target.is_file():
            raise Http404()
        return FileResponse(target.open('rb'))
    index = dist / 'index.html'
    if not index.exists():
        return HttpResponse('Build the frontend first: npm --prefix frontend run build', status=503,
                            headers={'Cache-Control': 'no-store'})
    # Always load the current HTML entry point so browsers discover the current
    # hashed bundle after an update instead of retaining obsolete controls.
    return FileResponse(index.open('rb'), content_type='text/html',
                        headers={'Cache-Control': 'no-store'})
