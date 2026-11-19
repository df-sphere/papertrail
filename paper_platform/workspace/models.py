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
    expires_at = models.DateTimeField()
    paper_ids = models.JSONField(default=list)


class LoginAttempt(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField()
