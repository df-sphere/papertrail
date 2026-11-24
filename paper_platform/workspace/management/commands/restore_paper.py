import json
from pathlib import Path
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from workspace.archive import Archive, ArchiveError
from workspace.models import Membership
from workspace.views import index_record


class Command(BaseCommand):
    help = 'Offline restore of an administrator-trusted export into an empty archive; does not import accounts or privileges.'

    def add_arguments(self, parser):
        parser.add_argument('file')
        parser.add_argument('--owner')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        path = Path(options['file'])
        if path.stat().st_size > 32 * 1024 * 1024:
            raise CommandError('Stage 1 recovery exports are limited to 32 MB')
        owner = None
        if not options['dry_run']:
            owner = get_user_model().objects.filter(username=options['owner'], is_active=True).first()
            if not owner:
                raise CommandError('Supply --owner with an existing active human account')
        try:
            from workspace.discussions import validate_export, restore
            bundle = json.loads(path.read_bytes())
            discussion = bundle.pop('discussions', None)
            if discussion is not None:
                validate_export(discussion, bundle['records'])
                if Archive(bundle['paper_id']).path.exists():
                    restore(Archive(bundle['paper_id']), discussion, dry_run=True)
            record = Archive.restore_bundle(bundle,dry_run=options['dry_run'])
            if discussion is not None and not options['dry_run']:
                restore(Archive(record['paper_id']), discussion)
        except (ArchiveError, ValueError) as error:
            raise CommandError(str(error))
        if options['dry_run']:
            self.stdout.write(f'Validated {record["paper_id"]} at {record["id"]}; no paper or permissions imported.')
            return
        Membership.objects.get_or_create(paper_id=record['paper_id'], user=owner, defaults={'role': 'owner'})
        index_record(record)
        self.stdout.write(f'Restored {record["paper_id"]} at {record["id"]}. Imported attribution is retained archival metadata, not verified local authorship.')
