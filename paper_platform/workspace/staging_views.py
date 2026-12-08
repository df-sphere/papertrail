"""The website and agent tools share these authenticated staging endpoints."""
import base64
from django.utils.http import content_disposition_header
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from django.http import HttpResponse

from . import staging
from .archive import ArchiveError, Conflict, uid
from .auth import attribution
from .agent_permissions import CAPABILITIES, clean_permissions, effective, require
from .models import Agent, Membership, PaperUpstream, StagingProposal, StagingRevision, StagingCredential
from .views import access, accept_record, human_only


@api_view(['GET', 'PATCH'])
def agent_permissions_view(request, agent_id):
    human_only(request)
    agent = Agent.objects.filter(pk=agent_id, owner=request.user).first()
    if not agent:
        raise NotFound()
    if request.method == 'PATCH':
        if set(request.data) != {'permissions'}:
            raise ArchiveError('Provide the agent permissions object.')
        agent.permissions = clean_permissions(request.data['permissions'])
        agent.save(update_fields=['permissions'])
    return Response({'id': str(agent.pk), 'permissions': effective(agent),
                     'capabilities': {key: label for key, (label, _) in CAPABILITIES.items()}},
                    headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
def capabilities_view(request):
    return Response({'actor': dict(attribution(request)),
                     'agent_worker': {'protocols': [1]},
                     'permissions': effective(request.auth) if isinstance(request.auth, Agent) else
                         {key: 'allowed' for key in CAPABILITIES},
                     'capabilities': {key: label for key, (label, _) in CAPABILITIES.items()}},
                    headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
def staging_inbox_view(request):
    removed = PaperUpstream.objects.filter(removed_at__isnull=False).values('paper_id')
    papers = Membership.objects.filter(user=request.user).exclude(paper_id__in=removed).values('paper_id')
    # List cards need metadata only; drafts can contain megabytes of evidence.
    rows = StagingProposal.objects.filter(paper_id__in=papers).exclude(status='deleted').defer('state', 'merge_paper', 'resolutions', 'runs')
    rows = filter_kind(rows, request)
    if request.query_params.get('mine') == '1':
        from django.db.models import Q
        rows = rows.filter(Q(owner=request.user) | Q(actor__owner_id=str(request.user.pk)))
    if request.query_params.get('closed') != '1':
        rows = rows.filter(status__in=staging.OPEN)
    if isinstance(request.auth, Agent):
        rows = rows.filter(paper_id__in=request.auth.paper_ids)
    archives, items = {}, []
    for row in list(rows[:200]):
        if row.paper_id not in archives:
            archive = access(request, row.paper_id)
            archives[row.paper_id] = archive, archive.records()
        archive, records = archives[row.paper_id]
        item = staging.describe(archive, row, attribution(request), detail=False, records=records)
        item['paper_title'] = archive.head('master', records)['state']['title']
        items.append(item)
    return Response({'items': items}, headers={'Cache-Control': 'private, no-store'})


def filter_kind(rows, request):
    kind = request.query_params.get('kind', '')
    if kind == 'content':
        return rows.filter(merge_source_branch='')
    if kind == 'merge':
        return rows.exclude(merge_source_branch='')
    if kind:
        raise ArchiveError('Choose content or merge for the review kind.')
    return rows


@api_view(['GET', 'POST'])
def staging_list_view(request, paper_id):
    archive = access(request, paper_id, edit=request.method == 'POST')
    actor = attribution(request)
    if request.method == 'POST':
        row = staging.create(archive, request, actor, request.data, request.headers.get('Idempotency-Key', ''))
        job = getattr(request, 'chat_job', None)
        if job:
            from .models import ChatJob
            from .archive import Conflict
            bound = ChatJob.objects.filter(pk=job.pk, proposal_id__isnull=True).update(proposal=row)
            if not bound and ChatJob.objects.get(pk=job.pk).proposal_id != row.pk:
                raise Conflict('This chat request already has a proposal.')
        return Response(staging.describe(archive, row, actor), status=201)
    rows = filter_kind(StagingProposal.objects.filter(paper_id=paper_id).exclude(status='deleted'), request)
    if request.query_params.get('branch'):
        rows = rows.filter(branch=request.query_params['branch'])
    rows = list(rows[:200])
    records = archive.records()
    return Response([staging.describe(archive, row, actor, detail=False, records=records) for row in rows],
                    headers={'Cache-Control': 'private, no-store'})


@api_view(['GET', 'POST', 'DELETE'])
def staging_detail_view(request, paper_id, proposal_id):
    archive = access(request, paper_id, edit=request.method == 'POST')
    actor = attribution(request)
    if request.method == 'DELETE':
        staging.delete_draft(archive, request, actor, proposal_id, request.data,
                             request.headers.get('Idempotency-Key', ''))
        return Response(status=204)
    if request.method == 'POST':
        row, record = staging.update(archive, request, actor, proposal_id, request.data,
                                      request.headers.get('Idempotency-Key', ''))
        if record:
            accept_record(record)
    else:
        row = staging.get_proposal(archive, proposal_id)
    if request.method == 'GET' and request.query_params.get('revision'):
        try:
            revision = int(request.query_params['revision'])
        except ValueError:
            raise ArchiveError('Invalid proposal revision.')
        retained = StagingRevision.objects.filter(proposal=row, revision=revision).first()
        if not retained:
            raise NotFound('Proposal revision not found.')
        row.merge_paper = retained.snapshot.get('merge_paper', {})
        for key, value in retained.snapshot.items():
            setattr(row, key, value)
        row.revision = revision
        result = staging.describe(archive, row, actor)
        result.update(historical=True, can_edit=False, can_approve=False, can_delete=False)
        return Response(result, headers={'Cache-Control': 'private, no-store'})
    return Response(staging.describe(archive, row, actor), headers={'Cache-Control': 'private, no-store'})


@api_view(['POST'])
def staging_credential_view(request, paper_id, proposal_id):
    import hashlib
    import secrets
    from datetime import timedelta
    from django.utils import timezone
    archive = access(request, paper_id, edit=True)
    row = staging.get_proposal(archive, proposal_id)
    require(request, 'content', staging=True)
    if not isinstance(request.auth, Agent) or not staging.can_edit(archive, archive.records(), row, attribution(request)):
        raise PermissionDenied('Only an authorized agent belonging to this proposal owner can request a task credential.')
    if row.status not in staging.OPEN or not row.review_required:
        raise ArchiveError('Task credentials are for open review-first proposals.')
    token = secrets.token_urlsafe(36)
    expires = timezone.now() + timedelta(days=7)
    if request.auth.expires_at:
        expires = min(expires, request.auth.expires_at)
    StagingCredential.objects.create(agent=request.auth, proposal=row, expires_at=expires,
                                     token_hash=hashlib.sha256(token.encode()).hexdigest())
    return Response({'token': token, 'expires_at': expires, 'review_url': staging.review_url(row)},
                    status=201, headers={'Cache-Control': 'private, no-store'})


@api_view(['POST'])
def staging_comment_view(request, paper_id, proposal_id):
    archive = access(request, paper_id)
    require(request, 'comments')
    row = staging.comment(archive, attribution(request), proposal_id, request.data,
                          request.headers.get('Idempotency-Key', ''))
    return Response(staging.describe(archive, row, attribution(request)), headers={'Cache-Control': 'private, no-store'})


@api_view(['POST'])
def staging_preview_view(request, paper_id, proposal_id):
    archive = access(request, paper_id)
    with archive.lock():
        row = staging.get_proposal(archive, proposal_id)
        if row.revision != request.data.get('expected_revision'):
            raise Conflict('The proposal changed. Reload it before compiling the preview.')
        state, conflicts = staging.comparison(archive, row, archive.records())
        from . import merge_tasks
        records = archive.records()
        if row.merge_source_branch and (merge_tasks.stale(archive, row, records) or archive.head(row.branch, records)['id'] != row.target_commit):
            raise Conflict('A merge branch changed. Refresh the comparison before compiling.')
        if any(c['resolution'] is None for c in conflicts):
            raise Conflict('Resolve every conflict before compiling the combined preview.')
        _, pdf = staging.assembled(archive, state, row.target_commit)
        if pdf is None:
            raise ArchiveError('This proposal has no manuscript to preview.')
        return Response({'pdf_base64': base64.b64encode(pdf).decode(), 'revision': row.revision},
                        headers={'Cache-Control': 'private, no-store'})


@api_view(['GET'])
def staging_artifact_view(request, paper_id, proposal_id, digest):
    archive = access(request, paper_id)
    row = staging.get_proposal(archive, proposal_id)
    state = row.state
    if request.query_params.get('revision'):
        try:
            revision = int(request.query_params['revision'])
        except ValueError:
            raise ArchiveError('Invalid proposal revision.')
        saved = StagingRevision.objects.filter(proposal=row, revision=revision).first()
        if not saved:
            raise NotFound()
        row.merge_paper = saved.snapshot.get('merge_paper', {})
        for key, value in saved.snapshot.items():
            setattr(row, key, value)
        state = row.state
    combined, _ = staging.comparison(archive, row, archive.records())
    # Refreshed comparisons also show evidence newly committed by the owner.
    # Retain access to both versions while a conflict is being reviewed.
    artifact = state['artifacts'].get(digest) or combined['artifacts'].get(digest)
    if not artifact:
        raise NotFound('File is not part of this proposal revision.')
    from .conflicts import file_name
    from .evidence import FIGURE_TYPES
    from .paper_identity import manuscript_filename
    named_state = state if digest in state['artifacts'] else combined
    name = file_name(named_state, digest) if artifact.get('kind') == 'experiment-file' else manuscript_filename(paper_id, named_state, artifact, request.query_params.get("name"))
    response = HttpResponse(archive.artifact(digest, artifact['size']), content_type=artifact['media_type'])
    response['Content-Disposition'] = content_disposition_header(artifact['media_type'] not in FIGURE_TYPES or request.query_params.get('download') == '1',
                                                               name)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response
