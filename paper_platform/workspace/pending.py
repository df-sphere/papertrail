"""Personal action lists across the selected paper's branches."""
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view

from .archive import ArchiveError, ancestors, branch_heads
from .auth import AttributedActor
from .agent_permissions import require, level
from .branch_policy import can_edit_branch
from .community import response, selected_user, reminder_json
from .comments import GENERAL
from .discussions import ensure_migrated, materialize
from .models import AgentApproval, Agent, Membership, PaperUpstream, Reminder, RoomThread, StagingProposal
from .views import access
from . import staging


def general_comment(comment):
    return comment.get('recipient', GENERAL).get('kind') == 'general'


def addressed(comments, identities):
    return [comment for comment in comments
            if general_comment(comment) or comment.get('recipient', {}).get('id') in identities]


def participant_actor(user, membership, registration):
    return AttributedActor({'id': f'human:{user.pk}', 'kind': 'human', 'owner_id': str(user.pk),
        'username': user.username, 'label': user.get_full_name() or user.username,
        'deletion_admin': user.username == 'root' and user.is_superuser},
        registration.imported_branches if registration else (),
        master_writer=user.username == 'root' and user.is_superuser,
        content_editor=membership.role in ('owner', 'editor'))


@api_view(['GET'])
def inbox(request, paper_id):
    archive = access(request, paper_id)
    comments_enabled = level(request, 'comments') != 'disabled'
    user = selected_user(request, paper_id)
    members = Membership.objects.filter(paper_id=paper_id, user__is_active=True).select_related('user').order_by('user__username')
    member = members.get(user=user)
    actor = participant_actor(user, member, PaperUpstream.objects.filter(paper_id=paper_id).first())
    identities = {f'human:{user.pk}'} | {f'agent:{identity}' for identity in Agent.objects.filter(owner=user).values_list('id', flat=True)}
    records = archive.records()
    heads = branch_heads(records)
    values = ensure_migrated(archive, records) if comments_enabled else []
    items, conversations = [], {}
    for branch, head in (heads.items() if comments_enabled else []):
        if branch.startswith('review/'):
            continue
        for thread in materialize(values, ancestors(records, head['id'])).values():
            if thread.get('deleted') or thread.get('resolved') or thread['target']['kind'] == 'review':
                continue
            mentions = addressed(thread['comments'], identities)
            if not mentions:
                continue
            key = (thread['id'], thread['version'])
            if key not in conversations:
                latest = mentions[-1]
                conversations[key] = {'id': 'comment:' + thread['id'] + ':' + thread['version'],
                    'kind': 'comment', 'source': 'paper', 'thread_id': thread['id'], 'target': thread['target'],
                    'title': thread['comments'][0]['body'][:240], 'body': latest['body'][:1000],
                    'actor': latest['actor'], 'recipient': latest['recipient'], 'status': 'open',
                    'general': any(general_comment(comment) for comment in mentions),
                    'created_at': latest['created_at'], 'branch': branch, 'branches': [],
                    'origin_commit': thread['commit_id'], 'origin_branch': thread['branch'],
                    'anchor': thread.get('anchor')}
            item = conversations[key]
            item['branches'].append(branch)
            if branch == thread['branch']:
                item['branch'] = branch
    items.extend(conversations.values())
    room_threads = RoomThread.objects.filter(room__paper_id=paper_id, resolved=False).select_related('room') if comments_enabled else []
    for thread in room_threads:
        mentions = addressed(thread.comments, identities)
        if mentions:
            latest = mentions[-1]
            items.append({'id': 'room-comment:' + str(thread.pk), 'kind': 'comment', 'source': 'room',
                'room_id': str(thread.room_id), 'room_title': thread.room.title, 'thread_id': str(thread.pk),
                'title': thread.comments[0]['body'][:240], 'body': latest['body'][:1000],
                'actor': latest['actor'], 'recipient': latest['recipient'], 'status': 'open',
                'general': any(general_comment(comment) for comment in mentions),
                'created_at': latest['created_at']})
    rows = StagingProposal.objects.filter(paper_id=paper_id, status__in=staging.OPEN).filter(
        Q(owner=user) | Q(actor__owner_id=str(user.pk))).defer('state', 'merge_paper', 'resolutions', 'runs')
    for row in rows:
        merge = bool(row.merge_source_branch)
        if not merge and (row.status != 'ready' or row.owner_id != user.pk):
            continue
        detail = staging.describe(archive, row, actor, detail=False, records=records)
        if not merge and not detail['can_approve']:
            continue
        items.append({'id': ('merge:' if merge else 'draft:') + str(row.pk),
            'kind': 'merge' if merge else 'draft', 'title': row.title, 'branch': row.branch,
            'source_branch': row.merge_source_branch, 'status': row.status, 'stale': detail['stale'],
            'can_approve': detail['can_approve'], 'actor': row.actor, 'review_url': detail['review_url'],
            'created_at': row.updated_at.isoformat()})
    # Retained older merge reviews remain actionable without rewriting their history.
    from .merging import MergeReview
    for review in MergeReview(archive).list(records):
        if review['status'] in ('open', 'stale') and can_edit_branch(records, review['target_branch'], actor):
            items.append({'id': 'legacy-merge:' + review['id'], 'kind': 'merge', 'legacy': True,
                'title': review['rationale'], 'branch': review['target_branch'], 'source_branch': review['source_branch'],
                'status': review['status'], 'created_at': review['updated_at'], 'review_id': review['id']})
    for row in AgentApproval.objects.filter(owner=user, status='pending', expires_at__gt=timezone.now(),
            path__startswith=f'/api/papers/{paper_id}/').select_related('agent'):
        items.append({'id': 'approval:' + str(row.pk), 'kind': 'approval',
            'title': row.agent.name + ': ' + row.capability, 'status': 'pending',
            'can_approve': user.pk == request.user.pk and not isinstance(request.auth, Agent),
            'review_url': '/?approval=' + str(row.pk) if user.pk == request.user.pk else '',
            'created_at': row.created_at.isoformat()})
    if level(request, 'reminders') != 'disabled':
        for row in Reminder.objects.filter(paper_id=paper_id, owner=user):
            if row.status != 'done' or request.query_params.get('include_done') == '1':
                items.append({'kind': 'reminder', **reminder_json(row, request.user), 'id': 'reminder:' + str(row.pk), 'reminder_id': str(row.pk)})
    counts = {kind: sum(item['kind'] == kind and item.get('status') != 'done' for item in items)
              for kind in ('comment', 'draft', 'merge', 'reminder', 'approval')}
    # General comments are a subset of comments, not additional pending actions.
    pending_count = sum(counts.values())
    counts['general_comment'] = sum(item['kind'] == 'comment' and item['general'] for item in items)
    kind = request.query_params.get('kind', '')
    if kind and kind not in counts:
        raise ArchiveError('Choose comments, general comments, draft approvals, merge reviews, agent approvals or reminders.')
    if kind == 'general_comment':
        items = [item for item in items if item['kind'] == 'comment' and item['general']]
    elif kind:
        items = [item for item in items if item['kind'] == kind]
    items.sort(key=lambda item: (item['created_at'], item['id']), reverse=True)
    try:
        offset = int(request.query_params.get('offset', '0'))
        if offset < 0:
            raise ValueError()
    except ValueError:
        raise ArchiveError('Invalid action-list offset.')
    root = request.user.username == 'root' and request.user.is_superuser
    can_choose = root and (not isinstance(request.auth, Agent) or level(request, 'users') != 'disabled')
    return response({'paper_id': str(paper_id), 'viewer_id': str(request.user.pk),
        'user': {'id': str(user.pk), 'username': user.username}, 'can_choose_user': can_choose,
        'users': [{'id': str(row.user_id), 'username': row.user.username} for row in members] if can_choose else [],
        'items': items[offset:offset + 50], 'total': len(items), 'next_offset': offset + 50 if len(items) > offset + 50 else None,
        'counts': counts, 'pending_count': pending_count})
