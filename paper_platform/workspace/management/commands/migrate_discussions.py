from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand
from workspace.archive import Archive
from workspace.discussions import ensure_migrated


class Command(BaseCommand):
    help = 'Import retained comments into the database without rewriting paper commits. Safe to repeat.'

    def handle(self, *args, **options):
        count = 0
        for path in sorted((Path(settings.ARCHIVE_ROOT) / 'papers').glob('*')):
            if (path / 'commits').is_dir():
                values = ensure_migrated(Archive(path.name))
                self.stdout.write(f'{path.name}: {len(values)} discussion history events')
                count += 1
        self.stdout.write(f'Checked {count} paper archives; retained commits are unchanged.')
