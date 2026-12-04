"""Process queued notifications without keeping a browser or agent connected."""
import logging
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from workspace.email_notifications import configuration, discover_tasks, due_ids, deliver_one
from runtime_lock import RuntimeInUse, RuntimeLock


class Command(BaseCommand):
    help = 'Send Resend notifications. Requires RESEND_API_KEY, PAPER_EMAIL_FROM and PAPER_PUBLIC_URL. No mail is sent without valid configuration.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Discover new tasks, process up to 20 queued emails, then exit.')

    def handle(self, *args, **options):
        stopped = threading.Event()
        for kind in (signal.SIGTERM, signal.SIGINT):
            signal.signal(kind, lambda *_: stopped.set())
        # One sender per shared runtime, including invocations on another host.
        try:
            lock = RuntimeLock(settings.RUNTIME / 'email-worker.lock')
            lock.__enter__()
        except RuntimeInUse as error:
            self.stderr.write(str(error))
            return
        try:
            self.stdout.write('Email worker started; delivery waits for sender configuration.')
            while not stopped.is_set():
                close_old_connections()
                try:
                    if configuration()['configured']:
                        discover_tasks()
                        for identity in due_ids():
                            if stopped.is_set():
                                break
                            if deliver_one(identity):
                                stopped.wait(0.6)  # Stay below Resend's default 2 requests/second.
                except Exception:
                    logging.getLogger(__name__).exception('Email worker cycle failed; retrying next cycle.')
                if options['once']:
                    return
                stopped.wait(settings.PAPER_EMAIL_INTERVAL)
        finally:
            lock.__exit__()
