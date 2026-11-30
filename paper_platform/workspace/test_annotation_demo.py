import io
import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from .archive import Archive
from .discussions import read, write
from .management.commands.seed_annotation_demo import demo_id, document
from .models import Membership
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AnnotationDemoTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        local = override_settings(DEBUG=True, RUNTIME=Path(self.temp.name))
        local.enable()
        self.addCleanup(local.disable)
        call_command('seed_demo', stdout=io.StringIO())
        self.credentials = (settings.RUNTIME / 'demo-access.json').read_bytes()
        self.base = json.loads(self.credentials)['paper_ids'][0]
        self.pid = demo_id(self.base)

    def seed(self):
        call_command('seed_annotation_demo', stdout=io.StringIO())

    def test_separate_multipage_example_preserves_existing_papers_and_accounts(self):
        before = {p: p.read_bytes() for p in settings.ARCHIVE_ROOT.rglob('*') if p.is_file()}
        users = list(get_user_model().objects.order_by('id').values())
        self.seed()
        self.assertTrue(all(p.read_bytes() == data for p, data in before.items()))
        self.assertEqual(list(get_user_model().objects.order_by('id').values()), users)
        self.assertEqual((settings.RUNTIME / 'demo-access.json').read_bytes(), self.credentials)
        self.assertEqual(Membership.objects.filter(paper_id=self.pid).count(), 3)
        archive = Archive(self.pid)
        threads = read(archive, 'master')['threads']
        self.assertEqual(sorted(t['anchor']['page'] for t in threads.values()), [1, 2, 2, 3])
        self.assertEqual(len(archive.records()), 2)
        self.assertEqual(archive.head()['state']['threads'], {})
        data, _ = document()
        self.assertEqual(data, document()[0])
        self.assertTrue(all(t['anchor']['commit_id'] == archive.head()['id'] for t in threads.values()))

    def test_rerun_preserves_edited_content_resolved_comments_and_removed_membership(self):
        self.seed()
        archive = Archive(self.pid)
        first = archive.head()
        thread = next(iter(read(archive, 'master')['threads'].values()))
        from uuid import uuid4
        write(archive, 'master', first['id'], {'type': 'resolve', 'id': thread['id'], 'resolved': True},
              first['actor'], str(uuid4()))
        archive.publish(first['id'], str(uuid4()), first['actor'], 'User edit',
                        {'type': 'metadata', 'title': 'My edited example', 'description': 'Retain this change'})
        Membership.objects.filter(paper_id=self.pid, user__username='professor').delete()
        records, comments = archive.export(), read(archive, 'master')
        self.seed()
        self.assertEqual(archive.export(), records)
        self.assertEqual(read(archive, 'master'), comments)
        self.assertEqual(Membership.objects.filter(paper_id=self.pid).count(), 2)

    def test_production_and_missing_demo_are_rejected(self):
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            self.seed()
        with override_settings(RUNTIME=Path(self.temp.name)/'missing'), self.assertRaises(CommandError):
            self.seed()
        self.assertEqual(Archive(self.pid).records(), [])
