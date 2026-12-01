"""Request-wide restrictions that also apply outside the MCP connector."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied


class WorkspacePermission(IsAuthenticated):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        job = getattr(request, 'chat_job', None)
        if job:
            from .chat import restrict_job
            restrict_job(request, job)
        credential = getattr(request, 'staging_credential', None)
        if credential:
            proposal = credential.proposal
            prefix = f'/api/papers/{proposal.paper_id}/'
            path = request.path
            # Task credentials are attenuated: paper reads, their own draft and
            # its comments/preview. No sibling proposals or administrative access.
            scoped = prefix + f'staging/{proposal.pk}/'
            read = request.method in ('GET', 'HEAD', 'OPTIONS')
            allowed = path.startswith(scoped) or (read and (
                path in ('/api/capabilities/', '/api/schema/') or
                path.startswith(prefix) and '/staging/' not in path and '/conflicts/' not in path))
            if not allowed or (not read and (proposal.status not in ('draft', 'ready', 'changes_requested')
                                            or request.data.get('action') in ('publish', 'reject', 'request_changes'))):
                raise PermissionDenied('This credential is restricted to its review task. Human approval is required to publish.')
        from .models import Agent
        if isinstance(request.auth, Agent):
            from .approvals import begin
            begin(request)
        return True
