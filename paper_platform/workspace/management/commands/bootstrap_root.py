"""Local administrator provisioning/recovery; never creates demonstration data."""
import getpass
import sys
import warnings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from workspace.models import Agent


class Command(BaseCommand):
    help = 'Create root once without sample data. Existing root is preserved. --reset-password explicitly recovers root and revokes its agents and other sessions.'

    def add_arguments(self, parser):
        parser.add_argument('--status', action='store_true', help='Report only whether root already exists.')
        parser.add_argument('--reset-password', action='store_true')
        parser.add_argument('--password-stdin', action='store_true', help='Read one password line from a private pipe; no password command-line argument.')

    def handle(self, *args, **options):
        users = get_user_model().objects
        existing = users.filter(username='root').first()
        if options['status']:
            self.stdout.write('present' if existing else 'absent')
            return
        if existing and (not existing.is_superuser or not existing.is_active):
            raise CommandError('Existing root is not an active administrator; refusing to change its privileges.')
        if existing and not options['reset_password']:
            self.stdout.write('Root already exists; password and accounts preserved.')
            return
        if not existing and users.exists():
            raise CommandError('Root bootstrap requires an empty account database; refusing to adopt unrelated accounts.')
        user = existing or get_user_model()(username='root', first_name='root', is_staff=True, is_superuser=True)
        if options['password_stdin']:
            if sys.stdin.isatty():
                raise CommandError('--password-stdin requires a private pipe.')
            password = sys.stdin.readline(1002).removesuffix('\n')
        else:
            with warnings.catch_warnings():
                warnings.simplefilter('error', getpass.GetPassWarning)
                try:
                    password = getpass.getpass('Root password (hidden): ')
                    if password != getpass.getpass('Repeat root password: '):
                        raise CommandError('Passwords do not match; nothing changed.')
                except (getpass.GetPassWarning, EOFError):
                    raise CommandError('A private terminal is required; alternatively use --password-stdin with a private pipe.') from None
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise CommandError(' '.join(error.messages)) from None
        with transaction.atomic():
            user.set_password(password)
            user.save()
            if existing:
                Agent.objects.filter(owner=user, active=True).update(active=False, revoked_at=timezone.now())
        self.stdout.write('Root password reset; other sessions and owned agent tokens invalidated.' if existing else 'Root created. Sign in to add papers and collaborators.')
