from django.conf import settings
from django.core.management.base import BaseCommand
from workspace.archive import Archive
from workspace.models import Paper
from workspace.views import index_record


class Command(BaseCommand):
    help = 'Validate retained common records and rebuild disposable paper/Git indexes. Accounts and access grants are untouched.'

    def handle(self, *args, **options):
        roots = settings.ARCHIVE_ROOT / 'papers'
        archives = [Archive(p.name) for p in roots.iterdir()] if roots.exists() else []
        heads = []
        for archive in archives:
            with archive.lock():
                records = archive.records()
                if records:
                    archive.rebuild_git(records)
                    heads.append(archive.head('master', records))
        for head in heads:
            index_record(head)
        self.stdout.write(f'Validated and rebuilt {len(heads)} paper indexes. Security state retained.')
