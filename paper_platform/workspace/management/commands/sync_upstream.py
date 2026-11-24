import signal
import threading

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from workspace.upstream import run_due


class Command(BaseCommand):
    help = 'Push configured papers after saves and periodically verify every branch; blank URLs stay local.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Check every configured paper once and exit.')

    def handle(self, *args, **options):
        if options['once']:
            self.stdout.write(f'Checked {run_due(force=True)} configured papers.')
            return
        stopped = threading.Event()
        for kind in (signal.SIGTERM, signal.SIGINT):
            signal.signal(kind, lambda *_: stopped.set())
        self.stdout.write('Upstream worker started; only papers with a configured Git URL are pushed.')
        while not stopped.is_set():
            close_old_connections()
            run_due()
            stopped.wait(1)
