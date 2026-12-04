import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Paper(models.Model):
    """Disposable index. Membership and identities intentionally live elsewhere."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    title = models.CharField(max_length=240)
    head = models.CharField(max_length=64)


class PaperNumber(models.Model):
    """Durable local identity; never delete when rebuilding indexes or removing papers."""
    number = models.BigAutoField(primary_key=True)
    paper_id = models.UUIDField(unique=True)


class Membership(models.Model):
    paper_id = models.UUIDField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.CharField(max_length=16, choices=[('owner', 'Owner'), ('editor', 'Editor'), ('reviewer', 'Reviewer')])

    class Meta:
        constraints = [models.UniqueConstraint(fields=['paper_id', 'user'], name='membership_unique')]


class Agent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    active = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True, default=None, editable=False)
    paper_ids = models.JSONField(default=list)
    permissions = models.JSONField(default=dict)
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='children')
    auto_reply_rooms = models.BooleanField(default=False)
    auto_reply_comments = models.BooleanField(default=False)
    last_seen = models.DateTimeField(null=True, default=None)


class UserPresence(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE)
    last_seen = models.DateTimeField()
    last_active = models.DateTimeField()


class LoginAttempt(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(db_index=True)


class UserPreferences(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True)
    # NULL means unset, allowing one-time import without replacing a saved choice.
    dark_mode = models.BooleanField(null=True, default=None)
    original_paper_colors = models.BooleanField(null=True, default=None)
    auto_compile = models.BooleanField(null=True, default=None)
    show_paper_comments = models.BooleanField(null=True, default=None)
    show_experiment_comments = models.BooleanField(null=True, default=None)
    show_resolved_paper_comments = models.BooleanField(null=True, default=None)
    show_resolved_experiment_comments = models.BooleanField(null=True, default=None)
    hide_resolved_general_conversations = models.BooleanField(null=True, default=None)
    pdf_zoom = models.PositiveSmallIntegerField(null=True, default=None)
    email_notifications = models.BooleanField(null=True, default=None)
    email_comments = models.BooleanField(null=True, default=None)
    email_chat_mentions = models.BooleanField(null=True, default=None)
    email_tasks = models.BooleanField(null=True, default=None)
    email_general_comments = models.BooleanField(null=True, default=None)
    email_enabled_at = models.DateTimeField(null=True, default=None)


class AccountEmail(models.Model):
    """Private verified delivery address, separate from collaborator identities."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE)
    address = models.EmailField(max_length=254, blank=True, default='')
    version = models.UUIDField(default=uuid.uuid4)
    verified_at = models.DateTimeField(null=True, default=None)
    code_hash = models.CharField(max_length=64, blank=True, default='')
    expires_at = models.DateTimeField(null=True, default=None)
    requested_at = models.DateTimeField(null=True, default=None)
    failed_attempts = models.PositiveSmallIntegerField(default=0)


class EmailDelivery(models.Model):
    """Durable outbox. Freeze provider payload before the first network attempt."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    email_version = models.UUIDField()
    recipient = models.EmailField(max_length=254)
    paper_id = models.UUIDField(null=True, default=None)
    category = models.CharField(max_length=16)
    event_key = models.CharField(max_length=240)
    reference = models.JSONField(default=dict)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default='pending', db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    lease = models.UUIDField(null=True, default=None)
    leased_until = models.DateTimeField(null=True, default=None)
    first_attempt_at = models.DateTimeField(null=True, default=None)
    sent_at = models.DateTimeField(null=True, default=None)
    provider_id = models.CharField(max_length=100, blank=True, default='')
    error = models.CharField(max_length=240, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'event_key'], name='email_event_user_unique')]


class RepositorySSHKey(models.Model):
    """Public metadata only. Private key bytes never enter the database or archive."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    git_url = models.CharField(max_length=2000, unique=True)
    public_key = models.TextField()
    fingerprint = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    last_test_at = models.DateTimeField(null=True, default=None)
    last_test_ok = models.BooleanField(null=True, default=None)
    last_test_message = models.CharField(max_length=1000, blank=True, default='')


class PaperUpstream(models.Model):
    paper_id = models.UUIDField(primary_key=True)
    git_url = models.CharField(max_length=2000, blank=True, default='')
    ssh_key = models.ForeignKey(RepositorySSHKey, null=True, default=None, on_delete=models.PROTECT)
    generation = models.PositiveIntegerField(default=0)
    requested_sequence = models.PositiveIntegerField(default=0)
    requested_discussion_revision = models.PositiveIntegerField(default=0)
    discussion_backup = models.JSONField(default=dict)
    next_attempt_at = models.DateTimeField(null=True, default=None, db_index=True)
    checked_at = models.DateTimeField(null=True, default=None)
    branches = models.JSONField(default=dict)
    removed_at = models.DateTimeField(null=True, default=None)
    imported_branches = models.JSONField(default=list)
    registration_key = models.UUIDField(null=True, unique=True)
    registration_hash = models.CharField(max_length=64, blank=True, default='')


class DiscussionLog(models.Model):
    """Durable discussion history, independent of the content commit sequence."""
    paper_id = models.UUIDField(primary_key=True)
    revision = models.PositiveIntegerField(default=0)
    imported_sequence = models.PositiveIntegerField(default=0)


class DiscussionEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper = models.ForeignKey(DiscussionLog, on_delete=models.PROTECT)
    sequence = models.PositiveIntegerField()
    request_id = models.UUIDField()
    value = models.JSONField()

    class Meta:
        ordering = ['sequence']
        constraints = [
            models.UniqueConstraint(fields=['paper', 'sequence'], name='discussion_sequence_unique'),
            models.UniqueConstraint(fields=['paper', 'request_id'], name='discussion_request_unique'),
        ]


class ContentConflict(models.Model):
    """Durable competing submission; publishing it never rewrites a content head."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    branch = models.CharField(max_length=200)
    owner_id = models.CharField(max_length=100)
    base_commit = models.CharField(max_length=64)
    target_commit = models.CharField(max_length=64)
    incoming_actor = models.JSONField()
    incoming_state = models.JSONField()
    note = models.CharField(max_length=1000)
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    resolutions = models.JSONField(default=dict)
    audit = models.JSONField(default=list)
    revision = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, default='pending')
    result_commit = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [models.UniqueConstraint(fields=['paper_id', 'request_id'], name='content_conflict_request_unique')]


class StagingProposal(models.Model):
    """An unpublished workspace, owned by a human and editable by their agents."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    branch = models.CharField(max_length=200)
    merge_source_branch = models.CharField(max_length=200, blank=True, default='')
    merge_source_commit = models.CharField(max_length=64, blank=True, default='')
    merge_paper = models.JSONField(default=dict, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    actor = models.JSONField()
    title = models.CharField(max_length=240)
    base_commit = models.CharField(max_length=64)
    target_commit = models.CharField(max_length=64)
    state = models.JSONField()
    resolutions = models.JSONField(default=dict)
    runs = models.JSONField(default=list)
    review_required = models.BooleanField(default=True)
    status = models.CharField(max_length=24, default='draft')
    revision = models.PositiveIntegerField(default=1)
    result_commit = models.CharField(max_length=64, default='', blank=True)
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', 'id']
        constraints = [models.UniqueConstraint(fields=['paper_id', 'request_id'], name='staging_request_unique')]


class StagingRevision(models.Model):
    """Retain the exact draft each save, review and comment refers to."""
    proposal = models.ForeignKey(StagingProposal, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    actor = models.JSONField()
    action = models.CharField(max_length=24)
    snapshot = models.JSONField()
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['revision']
        constraints = [
            models.UniqueConstraint(fields=['proposal', 'revision'], name='staging_revision_unique'),
            models.UniqueConstraint(fields=['proposal', 'request_id'], name='staging_action_unique'),
        ]


class StagingComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    proposal = models.ForeignKey(StagingProposal, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    actor = models.JSONField()
    body = models.TextField()
    request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [models.UniqueConstraint(fields=['proposal', 'request_id'], name='staging_comment_unique')]


class StagingCredential(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE)
    proposal = models.ForeignKey(StagingProposal, on_delete=models.CASCADE)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class AgentApproval(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    capability = models.CharField(max_length=30)
    method = models.CharField(max_length=12)
    path = models.CharField(max_length=1000)
    request_hash = models.CharField(max_length=64)
    display = models.JSONField()
    status = models.CharField(max_length=24, default='pending')
    response = models.JSONField(null=True)
    response_status = models.PositiveIntegerField(null=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']


class Reminder(models.Model):
    """Personal paper-specific work notes; never advance a content branch."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    title = models.CharField(max_length=240)
    notes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=16, default='open')
    revision = models.PositiveIntegerField(default=1)
    actor = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', 'id']


class GeneralRoom(models.Model):
    """Shared conversation room for every participant of one paper."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True, default='')
    actor = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']


class RoomThread(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    room = models.ForeignKey(GeneralRoom, on_delete=models.PROTECT, related_name='threads')
    resolved = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)
    comments = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', 'id']


class RoomThreadView(models.Model):
    """One private display choice per participant/conversation, outside content history."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    thread = models.ForeignKey(RoomThread, on_delete=models.CASCADE, related_name='user_views')
    expanded = models.BooleanField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'thread'], name='room_thread_view_unique')]


class RoomMember(models.Model):
    room = models.ForeignKey(GeneralRoom, on_delete=models.PROTECT, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    actor = models.JSONField(default=dict)
    last_read_sequence = models.PositiveBigIntegerField(default=0)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'user'], name='room_member_unique')]


class RoomAgent(models.Model):
    room = models.ForeignKey(GeneralRoom, on_delete=models.CASCADE, related_name='agent_members')
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'agent'], name='room_agent_unique')]


class AgentInboxRequest(models.Model):
    """One addressed event; all execution paths compete for the same expiring claim."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT)
    paper_id = models.UUIDField(db_index=True)
    room = models.ForeignKey(GeneralRoom, null=True, on_delete=models.PROTECT)
    message = models.ForeignKey('RoomMessage', null=True, on_delete=models.PROTECT)
    source_id = models.CharField(max_length=80)
    source = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='queued')
    claim = models.UUIDField(null=True)
    claim_request = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    executor = models.CharField(max_length=80, default='', blank=True)
    job = models.OneToOneField('ChatJob', null=True, on_delete=models.PROTECT, related_name='inbox_request')
    result_hash = models.CharField(max_length=64, default='', blank=True)
    response_id = models.CharField(max_length=80, default='', blank=True)
    proposal = models.ForeignKey(StagingProposal, null=True, on_delete=models.PROTECT)
    detail = models.CharField(max_length=1000, default='', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['agent', 'source_id'], name='agent_inbox_event_unique')]
        ordering = ['created_at', 'id']


class RoomMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    room = models.ForeignKey(GeneralRoom, on_delete=models.PROTECT, related_name='messages')
    sequence = models.PositiveBigIntegerField()
    body = models.TextField(blank=True)
    actor = models.JSONField()
    reply_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)
    legacy_thread = models.ForeignKey(RoomThread, null=True, blank=True, on_delete=models.PROTECT)
    legacy_comment_id = models.CharField(max_length=36, blank=True, default='')

    class Meta:
        ordering = ['sequence']
        constraints = [models.UniqueConstraint(fields=['room', 'sequence'], name='room_message_sequence_unique')]


class RoomMention(models.Model):
    message = models.ForeignKey(RoomMessage, on_delete=models.PROTECT, related_name='mentions')
    recipient_id = models.CharField(max_length=80)
    recipient = models.JSONField()
    resolved = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)
    resolved_by = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['message', 'recipient_id'], name='room_mention_unique')]
        indexes = [models.Index(fields=['recipient_id', 'resolved'], name='room_mention_pending')]


class RoomAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    room = models.ForeignKey(GeneralRoom, on_delete=models.PROTECT, related_name='attachments')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    message = models.ForeignKey(RoomMessage, null=True, blank=True, on_delete=models.PROTECT, related_name='attachments')
    name = models.CharField(max_length=120)
    media_type = models.CharField(max_length=80)
    sha256 = models.CharField(max_length=64)
    size = models.PositiveIntegerField()
    content = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)


class RoomAccessRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    room = models.ForeignKey(GeneralRoom, on_delete=models.PROTECT, related_name='access_requests')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.TextField(blank=True, default='')
    status = models.CharField(max_length=16, default='pending')
    revision = models.PositiveIntegerField(default=1)
    actor = models.JSONField()
    decided_by = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'requester'], condition=models.Q(status='pending'), name='room_request_pending_unique')]


class CollaborationEvent(models.Model):
    """Retained, idempotent reminder and room changes in the private database."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    actor = models.JSONField()
    action = models.CharField(max_length=40)
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['paper_id', 'request_id'], name='collaboration_request_unique')]


class AgentService(models.Model):
    """A user-owned outbound worker; a heartbeat is not a model availability test."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT)
    provider = models.CharField(max_length=16)
    label = models.CharField(max_length=120)
    machine = models.CharField(max_length=240)
    working_directory = models.CharField(max_length=2000)
    instance = models.UUIDField()
    active_job = models.UUIDField(null=True)
    runtime_ready = models.BooleanField(default=False)
    paused = models.BooleanField(default=False)
    error = models.CharField(max_length=2000, blank=True, default='')
    last_seen = models.DateTimeField()
    stopped_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class EditorDraft(models.Model):
    """Incomplete editor buffers, deliberately separate from publish validation."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    branch = models.CharField(max_length=200)
    base_commit = models.CharField(max_length=64)
    kind = models.CharField(max_length=16)
    target = models.CharField(max_length=200, default='', blank=True)
    payload = models.JSONField(default=dict)
    revision = models.PositiveIntegerField(default=1)
    closed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class EditorDraftUpload(models.Model):
    draft = models.ForeignKey(EditorDraft, on_delete=models.CASCADE, related_name='files')
    sha256 = models.CharField(max_length=64)
    content = models.BinaryField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['draft', 'sha256'], name='editor_upload_unique')]


class EditorDraftRevision(models.Model):
    draft = models.ForeignKey(EditorDraft, on_delete=models.CASCADE, related_name='versions')
    revision = models.PositiveIntegerField()
    payload = models.JSONField()
    actor = models.JSONField()
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['draft', 'revision'], name='editor_draft_revision_unique'),
            models.UniqueConstraint(fields=['draft', 'request_id'], name='editor_draft_request_unique'),
        ]


class ChatConversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    paper_id = models.UUIDField(db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    service = models.ForeignKey(AgentService, on_delete=models.PROTECT)
    title = models.CharField(max_length=240)
    branch = models.CharField(max_length=200)
    session_id = models.CharField(max_length=240, blank=True, default='')
    archived = models.BooleanField(default=False)
    paused = models.BooleanField(default=False)
    client_state = models.JSONField(default=dict)
    creation_hash = models.CharField(max_length=64)
    inbox_scope = models.CharField(max_length=120, default='', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', 'id']
        constraints = [models.UniqueConstraint(fields=['service', 'session_id'],
                       condition=~models.Q(session_id=''), name='chat_service_session_unique')]


class ChatJob(models.Model):
    """Leased execution; uncertain interrupted work requires explicit recovery."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    conversation = models.ForeignKey(ChatConversation, on_delete=models.PROTECT, related_name='jobs')
    kind = models.CharField(max_length=16, default='message')
    body = models.TextField(default='', blank=True)
    context = models.JSONField(default=dict)
    review_first = models.BooleanField(default=True)
    status = models.CharField(max_length=24, default='queued')
    detail = models.CharField(max_length=2000, default='', blank=True)
    request_hash = models.CharField(max_length=64)
    claim = models.UUIDField(null=True)
    instance = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    token_hash = models.CharField(max_length=64, null=True, unique=True)
    proposal = models.ForeignKey(StagingProposal, null=True, on_delete=models.PROTECT)
    attempt = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at', 'id']


class ChatMessage(models.Model):
    id = models.BigAutoField(primary_key=True)
    conversation = models.ForeignKey(ChatConversation, on_delete=models.CASCADE, related_name='messages')
    job = models.ForeignKey(ChatJob, null=True, on_delete=models.PROTECT)
    role = models.CharField(max_length=16)
    body = models.TextField()
    metadata = models.JSONField(default=dict)
    event_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['conversation', 'event_id'], name='chat_message_event_unique')]


class ChatApproval(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    job = models.ForeignKey(ChatJob, on_delete=models.CASCADE, related_name='approvals')
    claim = models.UUIDField()
    runtime_id = models.CharField(max_length=240)
    kind = models.CharField(max_length=24, default='permission')
    payload = models.JSONField()
    status = models.CharField(max_length=16, default='pending')
    answer = models.JSONField(default=dict)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['job', 'claim', 'runtime_id'], name='chat_approval_runtime_unique')]
