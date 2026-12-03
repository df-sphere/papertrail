"""Revoke access without erasing accounts, authored records, or saved research."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound

from .archive import ArchiveError
from .models import Agent, AgentApproval, ChatApproval, ChatJob, Membership, StagingCredential, RoomMember, RoomAccessRequest


def confirmed(body, fields):
    if not isinstance(body, dict) or set(body) != set(fields) or body.get('confirmed') is not True:
        raise ArchiveError('Confirm this removal explicitly before continuing.')


def reserve_user(user_id):
    # An initial write serializes account/membership removals on SQLite as well
    # as PostgreSQL. Never permit the administrator account to remove itself.
    users = get_user_model().objects
    if not users.filter(pk=user_id).exclude(username='root').update(is_active=F('is_active')):
        if users.filter(pk=user_id, username='root').exists():
            raise ArchiveError('The root account and its paper access cannot be removed.')
        raise NotFound('User not found.')
    return users.get(pk=user_id)


def cancel_work(user, paper_id=None):
    now = timezone.now()
    jobs = ChatJob.objects.filter(conversation__owner=user,
        status__in=('queued', 'running', 'waiting_input', 'waiting_approval'))
    credentials = StagingCredential.objects.filter(agent__owner=user, expires_at__gt=now)
    if paper_id is not None:
        jobs = jobs.filter(conversation__paper_id=paper_id)
        credentials = credentials.filter(proposal__paper_id=paper_id)
    ids = list(jobs.values_list('pk', flat=True))
    jobs.update(status='cancelled', token_hash=None, updated_at=now,
                detail='Access removed by the administrator.')
    ChatApproval.objects.filter(job_id__in=ids, status='pending').update(status='cancelled', decided_at=now)
    credentials.update(expires_at=now)
    room_members = RoomMember.objects.filter(user=user)
    requests = RoomAccessRequest.objects.filter(requester=user, status='pending')
    if paper_id is not None:
        room_members = room_members.filter(room__paper_id=paper_id)
        requests = requests.filter(room__paper_id=paper_id)
    room_members.delete()
    from .models import RoomAgent, AgentInboxRequest
    from .agent_inbox import cancel_requests
    agents = RoomAgent.objects.filter(agent__owner=user)
    inbox = AgentInboxRequest.objects.filter(agent__owner=user)
    if paper_id is not None:
        agents = agents.filter(room__paper_id=paper_id)
        inbox = inbox.filter(paper_id=paper_id)
    agents.delete()
    cancel_requests(inbox, 'Paper access removed.')
    requests.update(status='cancelled', revision=F('revision')+1, updated_at=now,
                    decided_by={'kind':'system','label':'Paper access removed'})
    # Worker slots stay reserved until the worker acknowledges or its lease expires.


@transaction.atomic
def remove_user(user_id):
    user = reserve_user(user_id)
    for paper_id in Membership.objects.filter(user=user, role='owner').values_list('paper_id', flat=True):
        if not Membership.objects.filter(paper_id=paper_id, role='owner', user__is_active=True).exclude(user=user).exists():
            raise ArchiveError('This user is the last active owner of a paper. Assign another owner before removing the account.')
    get_user_model().objects.filter(pk=user.pk).update(is_active=False)
    Agent.objects.filter(owner=user, active=True).update(active=False, revoked_at=timezone.now())
    AgentApproval.objects.filter(owner=user, status__in=('pending', 'approved')).update(status='cancelled', updated_at=timezone.now())
    cancel_work(user)
    Membership.objects.filter(user=user).delete()
    return {'id': str(user.pk), 'username': user.username, 'removed': True}


@transaction.atomic
def remove_member(paper_id, username):
    if not isinstance(username, str) or not username or len(username) > 150:
        raise ArchiveError('Select a valid username.')
    user_id = get_user_model().objects.filter(username=username).values_list('pk', flat=True).first()
    if user_id is None:
        raise NotFound('User not found.')
    user = reserve_user(user_id)
    Membership.objects.filter(paper_id=paper_id, user=user).delete()
    cancel_work(user, paper_id)
