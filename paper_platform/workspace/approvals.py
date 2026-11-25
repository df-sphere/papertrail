"""Human approval of one exact delegated API request, without retaining secrets."""
from datetime import timedelta
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied
from .archive import ArchiveError, canonical, fingerprint, uid
from .models import AgentApproval

SECRET_FIELDS = {'password', 'current_password', 'token', 'private_key', 'secret', 'content_base64', 'pdf_base64'}


def redact(value):
    if isinstance(value, dict):
        return {k: '[not retained]' if k.lower() in SECRET_FIELDS else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def digest(request):
    if request.FILES:
        raise ArchiveError('Approval requests require JSON. Use staging for uploaded content.')
    from django.utils.crypto import salted_hmac
    return salted_hmac('papertrail-approved-action', canonical({'agent': str(request.auth.pk), 'method': request.method,
        'path': request.get_full_path(), 'body': request.data, 'key': request.headers.get('Idempotency-Key', '')}), algorithm='sha256').hexdigest()


class ApprovalRequired(APIException):
    status_code = 403
    default_code = 'approval_required'

    def __init__(self, row):
        super().__init__({'detail': 'This exact action requires your human owner to approve it before retrying.',
                         'approval_id': str(row.pk), 'approval_url': '/?approval=' + str(row.pk)})


class ApprovalReplay(APIException):
    status_code = 409
    default_code = 'approval_completed'

    def __init__(self, row):
        super().__init__({'detail': 'This approved action has already executed. Retained response omits secrets.',
                         'approval_id': str(row.pk), 'completed_status': row.response_status,
                         'completed_response': row.response})


def request_approval(request, capability):
    value = digest(request)
    row = AgentApproval.objects.filter(agent=request.auth, request_hash=value,
        status__in=('pending', 'approved'), expires_at__gt=timezone.now()).first()
    if row is None:
        row = AgentApproval.objects.create(agent=request.auth, owner=request.user, capability=capability,
            method=request.method, path=request.get_full_path(), request_hash=value, display=redact(request.data),
            expires_at=timezone.now() + timedelta(days=1))
    raise ApprovalRequired(row)


def begin(request):
    identity = request.headers.get('X-Papertrail-Approval')
    if not identity:
        return
    row = AgentApproval.objects.filter(pk=uid(identity), agent=request.auth, owner=request.user).first()
    if not row or row.request_hash != digest(request):
        raise PermissionDenied('Approval does not match this exact request and agent.')
    if row.status == 'completed':
        raise ApprovalReplay(row)
    if row.expires_at <= timezone.now() or row.status != 'approved':
        raise PermissionDenied('Approval is pending, expired or already being executed.')
    changed = AgentApproval.objects.filter(pk=row.pk, status='approved', expires_at__gt=timezone.now()).update(status='executing')
    if not changed:
        raise PermissionDenied('This approval is already being executed.')
    request._approved_action = row
    request._request._approved_action = row


def finish(request, response):
    row = getattr(request, '_approved_action', None)
    if not row:
        return
    status = response.status_code
    # Failed/uncertain executions never automatically replay a possibly completed
    # operation. The owner can inspect state and approve a fresh request.
    state = 'completed' if 200 <= status < 300 else 'failed'
    value = getattr(response, 'data', {'detail': 'No JSON response retained.'})
    import json
    from django.core.serializers.json import DjangoJSONEncoder
    encoded = json.dumps(redact(value), cls=DjangoJSONEncoder)
    retained = json.loads(encoded) if len(encoded) <= 65536 else {'detail': 'Large response omitted; inspect the resulting state.'}
    AgentApproval.objects.filter(pk=row.pk, status='executing').update(status=state,
        response=retained, response_status=status, updated_at=timezone.now())
