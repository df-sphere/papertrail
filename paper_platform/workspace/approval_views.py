from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import NotFound
from .archive import ArchiveError, Conflict
from .auth import attribution
from .models import Agent, AgentApproval
from .views import human_only


def describe(row):
    return {'id': str(row.pk), 'agent': row.agent.name, 'capability': row.capability,
        'method': row.method, 'path': row.path, 'request': row.display, 'status': row.status,
        'expires_at': row.expires_at, 'created_at': row.created_at,
        'response_status': row.response_status, 'response': row.response,
        'review_url': '/?approval=' + str(row.pk)}


@api_view(['GET'])
def approval_list(request):
    rows = AgentApproval.objects.filter(owner=request.user)
    if isinstance(request.auth, Agent):
        rows = rows.filter(agent=request.auth)
    return Response([describe(row) for row in rows.select_related('agent')[:100]])


@api_view(['GET', 'POST'])
def approval_detail(request, approval_id):
    rows = AgentApproval.objects.filter(pk=approval_id, owner=request.user)
    if isinstance(request.auth, Agent):
        rows = rows.filter(agent=request.auth)
    row = rows.select_related('agent').first()
    if not row:
        raise NotFound()
    if request.method == 'POST':
        human_only(request)
        action = request.data.get('action')
        if action not in ('approve', 'reject'):
            raise ArchiveError('Choose approve or reject.')
        if row.status != 'pending' or row.expires_at <= timezone.now() or not row.agent.active or (row.agent.expires_at and row.agent.expires_at <= timezone.now()):
            raise Conflict('This approval is expired, closed, or its agent has been revoked.')
        if not AgentApproval.objects.filter(pk=row.pk, status='pending').update(status='approved' if action == 'approve' else 'rejected', updated_at=timezone.now()):
            raise Conflict('This request has already been reviewed.')
        row.refresh_from_db()
    return Response(describe(row))
