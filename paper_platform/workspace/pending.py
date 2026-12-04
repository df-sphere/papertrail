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
from .recipients import recipient_identities, tagged_comments, tag_details
from .discussions import ensure_migrated, materialize
from .models import AgentApproval, Agent, Membership, PaperUpstream, Reminder, RoomThread, StagingProposal, RoomMember, RoomMessage, RoomMention, RoomAccessRequest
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
    return response(inbox_data(request, paper_id))


def inbox_data(request, paper_id, *, paginate=True):
    """Same permission-filtered action list for the website and email worker."""
    archive = access(request, paper_id)
    comments_enabled = level(request, 'comments') != 'disabled'
    user = selected_user(request, paper_id)
    members = Membership.objects.filter(paper_id=paper_id, user__is_active=True).select_related('user').order_by('user__username')
    member = members.get(user=user)
    actor = participant_actor(user, member, PaperUpstream.objects.filter(paper_id=paper_id).first())
    identities = recipient_identities(user)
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
                latest = (tagged_comments(mentions, identities) or mentions)[-1]
                conversations[key] = {'id': 'comment:' + thread['id'] + ':' + thread['version'],
                    'kind': 'comment', 'source': 'paper', 'thread_id': thread['id'], 'target': thread['target'],
                    'title': thread['comments'][0]['body'][:240], 'body': latest['body'][:1000],
                    'actor': latest['actor'], 'recipient': latest['recipient'], 'status': 'open',
                    'general': any(general_comment(comment) for comment in mentions),
                    'comment_id': latest['id'], **tag_details(mentions, identities),
                    'created_at': latest['created_at'], 'branch': branch, 'branches': [],
                    'origin_commit': thread['commit_id'], 'origin_branch': thread['branch'],
                    'anchor': thread.get('anchor')}
            item = conversations[key]
            item['branches'].append(branch)
            if branch == thread['branch']:
                item['branch'] = branch
    items.extend(conversations.values())
    # Private chat content is visible only when both the viewer and selected
    # inbox owner are actual room members. Root inbox filtering is no override.
    if comments_enabled:
        from .room_chat import message_query, message_data, request_data
        member_rooms = RoomMember.objects.filter(user=request.user,room__paper_id=paper_id).values('room_id')
        selected_rooms = RoomMember.objects.filter(user=user,room_id__in=member_rooms)
        if isinstance(request.auth, Agent):
            from .models import RoomAgent
            selected_rooms=selected_rooms.filter(room_id__in=RoomAgent.objects.filter(agent=request.auth).values('room_id'))
        selected_rooms=selected_rooms.values('room_id')
        mentioned_ids = RoomMention.objects.filter(message__room_id__in=selected_rooms,
            recipient_id__in=identities,resolved=False).values('message_id')
        messages = RoomMessage.objects.filter(pk__in=mentioned_ids).select_related('room').prefetch_related('mentions')
        for message in messages:
            tags = [m.recipient for m in message.mentions.all() if not m.resolved and m.recipient_id in identities]
            items.append({'id':'room-message:'+str(message.pk),'kind':'comment','source':'room',
                'room_id':str(message.room_id),'room_title':message.room.title,'message_id':str(message.pk),
                'comment_id':str(message.pk),'title':message.body[:240] or 'Attached file',
                'body':message.body[:1000],'actor':message.actor,'recipient':tags[0],
                'general':False,'tagged':True,'tagged_user':any(t['kind']=='user' for t in tags),
                'tagged_agents':[t for t in tags if t['kind']=='agent'],'tagged_comment_ids':[str(message.pk)],
                'status':'open','created_at':message.created_at.isoformat()})
        # Access-request metadata is deliberately visible to the entire paper.
        requests = RoomAccessRequest.objects.filter(room__paper_id=paper_id,status='pending',
            requester_id__in=members.values('user_id')).select_related('room','requester')
        for row in requests:
            data=request_data(row,request.user)
            items.append({'id':'room-access:'+str(row.pk),'kind':'room_access','source':'room',
                'room_id':str(row.room_id),'room_title':row.room.title,'access_request_id':str(row.pk),
                'title':row.requester.username+' requests access to '+row.room.title,'body':row.note,
                'actor':row.actor,'status':'pending','revision':row.revision,'created_at':row.created_at.isoformat(),
                'can_decide':data['can_decide'],'can_cancel':data['can_cancel']})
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
              for kind in ('comment', 'draft', 'merge', 'reminder', 'approval', 'room_access')}
    # General comments are a subset of comments, not additional pending actions.
    pending_count = sum(counts.values())
    counts['general_comment'] = sum(item['kind'] == 'comment' and item['general'] for item in items)
    counts['tagged_comment'] = sum(item['kind'] == 'comment' and item['tagged'] for item in items)
    kind = request.query_params.get('kind', '')
    if kind and kind not in counts:
        raise ArchiveError('Choose comments, general comments, tagged comments, draft approvals, merge reviews, agent approvals or reminders.')
    if kind == 'tagged_comment':
        items = [item for item in items if item['kind'] == 'comment' and item['tagged']]
    elif kind == 'general_comment':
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
    focus = request.query_params.get('focus', '')
    if focus:
        index = next((i for i, item in enumerate(items) if focus in
            (item['id'], item.get('comment_id'), item.get('thread_id'))), None)
        if index is not None:
            offset = index // 50 * 50
    return {'paper_id': str(paper_id), 'viewer_id': str(request.user.pk),
        'user': {'id': str(user.pk), 'username': user.username}, 'can_choose_user': can_choose,
        'users': [{'id': str(row.user_id), 'username': row.user.username} for row in members] if can_choose else [],
        'items': items[offset:offset + 50] if paginate else items, 'total': len(items), 'next_offset': offset + 50 if len(items) > offset + 50 else None,
        'counts': counts, 'pending_count': pending_count}
