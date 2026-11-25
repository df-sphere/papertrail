import uuid
from django.conf import settings
from django.db import models


class Paper(models.Model):
    """Disposable index. Membership and identities intentionally live elsewhere."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    title = models.CharField(max_length=240)
    head = models.CharField(max_length=64)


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


class LoginAttempt(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField()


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
