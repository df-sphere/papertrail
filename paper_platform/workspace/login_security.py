"""Database-backed limits for a client address and address/account pair."""
import hashlib
from datetime import timedelta
from django.contrib.auth import authenticate
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from .models import LoginAttempt

WINDOW = timedelta(minutes=15)


def login_attempt(request, username, password):
    now = timezone.now()
    address = request.META.get('REMOTE_ADDR', '')
    # Never read X-Forwarded-For here. The server's explicitly trusted proxy
    # middleware supplies REMOTE_ADDR and rejects untrusted forwarded headers.
    buckets = [(f'address:{address}', 100), (f'account:{address}|{username}', 8)]
    with transaction.atomic():
        # Reserve the write before any reads, including on the SQLite preview
        # where SELECT FOR UPDATE is a no-op. PostgreSQL locks this client row.
        address_key = hashlib.sha256(buckets[0][0].encode()).hexdigest()
        LoginAttempt.objects.filter(key=address_key).update(failures=F('failures'))
        rows = []
        for label, limit in buckets:
            key = hashlib.sha256(label.encode()).hexdigest()
            row, _ = LoginAttempt.objects.select_for_update().get_or_create(key=key, defaults={'started_at': now})
            if now - row.started_at >= WINDOW:
                row.failures, row.started_at = 0, now
            if row.failures >= limit:
                return None, max(1, int((row.started_at + WINDOW - now).total_seconds()))
            rows.append(row)
        user = authenticate(request, username=username, password=password)
        # The address bucket counts all requests, including successful sign-ins;
        # possessing one valid account cannot reset a password-spraying limit.
        rows[0].failures += 1
        rows[0].save()
        if user:
            rows[1].delete()
        else:
            rows[1].failures += 1
            rows[1].save()
        # Retain only live limit windows. Do not erase another active bucket.
        LoginAttempt.objects.filter(started_at__lt=now - WINDOW).delete()
    return user, None
