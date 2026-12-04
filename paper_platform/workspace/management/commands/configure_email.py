"""Configure sender locally without exposing a secret in shell history or arguments."""
import getpass
import json
import os
from pathlib import Path
import tempfile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from workspace.email_notifications import configuration


class Command(BaseCommand):
    help = 'Save owner-only Resend configuration. Prompts privately for the API key; sends no email. Restart the website after setup.'

    def add_arguments(self, parser):
        parser.add_argument('--from', dest='sender', required=True, help='Sender address on a verified Resend domain.')
        parser.add_argument('--url', required=True, help='Website URL used in notifications. HTTPS, or localhost HTTP for the preview.')

    def handle(self, *args, **options):
        key = getpass.getpass('Resend API key (hidden): ').strip()
        if not key:
            raise CommandError('No key supplied; configuration unchanged.')
        values = {'RESEND_API_KEY': key, 'PAPER_EMAIL_FROM': options['sender'], 'PAPER_PUBLIC_URL': options['url'].rstrip('/')}
        if not configuration(values)['configured']:
            raise CommandError('Enter a valid sender address and website URL; configuration unchanged.')
        path = Path(os.environ.get('PAPER_EMAIL_CONFIG', settings.RUNTIME / 'email-sender.json'))
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary = tempfile.mkstemp(prefix='.email-sender-', dir=path.parent)
        try:
            with os.fdopen(descriptor, 'w') as stream:
                os.fchmod(stream.fileno(), 0o600)
                json.dump(values, stream)
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
        self.stdout.write('Resend configuration saved privately. Restart Papertrail to activate it. No email was sent.')
