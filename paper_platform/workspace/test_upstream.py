import json
from pathlib import Path
import shutil
import subprocess
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .archive import Archive, ArchiveError, canonical, fingerprint, immutable_write, initial_state
from .models import Membership, PaperUpstream
from .tests import RuntimeMixin
from . import upstream


@override_settings(ALLOW_LOCAL_GIT_REMOTES=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class UpstreamTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.root = get_user_model().objects.create_superuser('root', password='test-password')
        self.actor = {'id': f'human:{self.root.pk}', 'kind': 'human', 'label': 'Root', 'deletion_admin': True}
        self.archive = Archive(str(uuid4()))
        self.first = self.archive.publish(None, str(uuid4()), self.actor, 'Initial paper', {'type': 'create'}, initial_state('Sync test'))
        Membership.objects.create(paper_id=self.archive.paper_id, user=self.root, role='owner')
        self.client = APIClient(); self.client.force_login(self.root)
        self.remote = Path(self.temp.name) / 'upstream.git'
        self.create_remote()

    def create_remote(self):
        subprocess.run(['git', 'init', '--bare', str(self.remote)], check=True, capture_output=True)

    def remote_git(self, *args):
        return subprocess.check_output(['git', '--git-dir', str(self.remote), *args])

    def configure(self):
        upstream.configure(self.archive, str(self.remote))

    def comment(self, text='Review note', branch='master'):
        head = self.archive.head(branch)
        return self.archive.publish(head['id'], str(uuid4()), self.actor, text,
                                    {'type': 'comment', 'body': text}, branch=branch)

    def statuses(self):
        return upstream.branch_statuses(self.archive, self.archive.records())

    def test_blank_url_stays_local_without_queue_or_push(self):
        with patch.object(upstream, 'git', side_effect=AssertionError('No Git network work')):
            upstream.enqueue(self.first)
            self.assertEqual(upstream.run_due(force=True), 0)
            self.assertEqual(self.statuses()['master']['state'], 'local_only')
            upstream.configure(self.archive, '')
            self.assertEqual(upstream.run_due(force=True), 0)

    def test_invalid_or_colliding_git_branch_names_are_not_published(self):
        self.archive.fork('draft', self.first['id'], 'master', self.first['id'], self.actor, 'Branch', str(uuid4()))
        before = self.archive.export()
        for name in ('draft/results', 'bad.lock', 'a..b', 'papertrail/archive', 'review'):
            with self.subTest(name=name), self.assertRaises(ArchiveError):
                self.archive.fork(name, self.first['id'], 'master', self.first['id'], self.actor, 'Invalid branch', str(uuid4()))
        self.assertEqual(self.archive.export(), before)

    def test_every_branch_and_complete_archive_are_pushed_without_rewriting(self):
        data = b'%PDF-1.4\nPublished figure fixture\n%%EOF'
        digest = fingerprint(data)
        immutable_write(self.archive.path / 'artifacts' / digest, data)
        self.archive.publish(self.first['id'], str(uuid4()), self.actor, 'Paper PDF',
            {'type': 'manuscript', 'artifact': {'sha256': digest, 'size': len(data), 'name': 'paper.pdf', 'media_type': 'application/pdf'}})
        head = self.archive.head()
        self.archive.fork('draft/results', head['id'], 'master', head['id'], self.actor, 'New results', str(uuid4()))
        self.comment('An experiment comment', 'draft/results')
        before = self.archive.export()
        self.configure()
        self.assertTrue(upstream.sync_paper(self.archive.paper_id))
        self.assertEqual(self.archive.export(), before)
        for name, record in upstream.branch_heads(self.archive.records()).items():
            self.assertEqual(self.remote_git('rev-parse', 'refs/heads/'+name).decode().strip(), record['git_commit'])
            self.assertEqual(self.statuses()[name]['state'], 'synchronized')
        self.assertEqual(self.remote_git('show', upstream.BACKUP_REF+':artifacts/'+digest), data)
        for record in self.archive.records():
            path = f'commits/{record["sequence"]:012d}-{record["id"]}.json'
            self.assertEqual(self.remote_git('show', upstream.BACKUP_REF+':'+path), canonical(record))

    def test_missing_remote_failure_is_retried_without_losing_local_save(self):
        shutil.rmtree(self.remote)
        self.configure()
        record = self.comment()
        upstream.enqueue(record)
        upstream.run_due()
        self.assertEqual(self.statuses()['master']['state'], 'failed')
        self.assertEqual(self.archive.head()['id'], record['id'])
        self.create_remote()
        upstream.run_due(force=True)
        self.assertEqual(self.statuses()['master']['state'], 'synchronized')

    def test_periodic_pass_finds_unqueued_branches_and_recreates_deleted_remote_refs(self):
        self.configure(); upstream.run_due()
        self.archive.fork('new', self.first['id'], 'master', self.first['id'], self.actor, 'Branch', str(uuid4()))
        PaperUpstream.objects.filter(paper_id=self.archive.paper_id).update(next_attempt_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(upstream.run_due(), 1)
        self.assertEqual(self.statuses()['new']['state'], 'synchronized')
        self.remote_git('update-ref', '-d', 'refs/heads/new')
        upstream.run_due(force=True)
        self.assertEqual(self.remote_git('rev-parse', 'refs/heads/new').decode().strip(), self.archive.head('new')['git_commit'])

    def test_new_save_during_push_remains_queued_and_is_not_marked_synchronized(self):
        self.configure()
        actual_git = upstream.git
        arrived = False
        def saving_git(archive, *args, **kwargs):
            nonlocal arrived
            if args[0] == 'push' and not arrived:
                arrived = True
                upstream.enqueue(self.comment('Arrived during push'))
            return actual_git(archive, *args, **kwargs)
        with patch.object(upstream, 'git', side_effect=saving_git):
            upstream.run_due()
        self.assertTrue(arrived)
        self.assertEqual(self.statuses()['master']['state'], 'pending')
        config = PaperUpstream.objects.get(paper_id=self.archive.paper_id)
        self.assertLessEqual(config.next_attempt_at, timezone.now())
        upstream.run_due()
        self.assertEqual(self.statuses()['master']['state'], 'synchronized')

    def test_rebuilt_git_index_produces_the_same_backup_history(self):
        self.comment(); self.configure(); upstream.run_due()
        previous = self.remote_git('rev-parse', upstream.BACKUP_REF)
        shutil.rmtree(self.archive.private / (self.archive.paper_id+'.git'))
        upstream.run_due(force=True)
        self.assertEqual(self.statuses()['master']['state'], 'synchronized')
        self.assertEqual(self.remote_git('rev-parse', upstream.BACKUP_REF), previous)

    def test_lost_remote_verification_recovers_without_duplicate_publication(self):
        self.configure()
        before = self.archive.export()
        actual_heads = upstream.remote_heads
        calls = 0
        def interrupted_readback(archive, url):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise upstream.PushError('Connection lost after pushing.')
            return actual_heads(archive, url)
        with patch.object(upstream, 'remote_heads', side_effect=interrupted_readback):
            upstream.run_due()
        self.assertEqual(self.statuses()['master']['state'], 'failed')
        pushed = self.remote_git('rev-parse', 'master')
        upstream.run_due(force=True)
        self.assertEqual(self.statuses()['master']['state'], 'synchronized')
        self.assertEqual(self.remote_git('rev-parse', 'master'), pushed)
        self.assertEqual(self.archive.export(), before)

    def test_unrelated_remote_branch_is_never_force_overwritten(self):
        self.configure(); upstream.run_due()
        # Move master to the archive commit: a valid, unrelated history.
        unrelated = self.remote_git('rev-parse', upstream.BACKUP_REF).decode().strip()
        self.remote_git('update-ref', 'refs/heads/master', unrelated)
        before = self.archive.export()
        upstream.run_due(force=True)
        self.assertEqual(self.statuses()['master']['state'], 'failed')
        self.assertEqual(self.remote_git('rev-parse', 'refs/heads/master').decode().strip(), unrelated)
        self.assertEqual(self.archive.export(), before)

    def test_papers_have_independent_remotes_and_disabling_one_stops_attempts(self):
        self.configure()
        other = Archive(str(uuid4()))
        other.publish(None, str(uuid4()), self.actor, 'Different paper', {'type':'create'}, initial_state('Other paper'))
        other_remote = Path(self.temp.name) / 'other.git'
        subprocess.run(['git','init','--bare',str(other_remote)],check=True,capture_output=True)
        upstream.configure(other, str(other_remote))
        self.assertEqual(upstream.run_due(), 2)
        self.assertEqual(json.loads(self.remote_git('show', upstream.BACKUP_REF+':paper.json'))['paper_id'], self.archive.paper_id)
        other_manifest = subprocess.check_output(['git','--git-dir',str(other_remote),'show',upstream.BACKUP_REF+':paper.json'])
        self.assertEqual(json.loads(other_manifest)['paper_id'], other.paper_id)
        upstream.configure(self.archive, '')
        self.assertEqual(self.statuses()['master']['state'], 'local_only')
        self.assertEqual(upstream.run_due(force=True), 1)

    def test_api_commit_queues_sync_without_waiting_for_network(self):
        self.configure()
        with patch.object(upstream, 'git', side_effect=AssertionError('HTTP saves must not wait for network')):
            response = self.client.post(f'/api/papers/{self.archive.paper_id}/changes/', {
                'branch':'master','expected_head':self.first['id'],'note':'Comment',
                'command':{'type':'comment','body':'Keep this save'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(PaperUpstream.objects.get(paper_id=self.archive.paper_id).requested_sequence, 1)
        self.assertEqual(PaperUpstream.objects.get(paper_id=self.archive.paper_id).requested_discussion_revision, 1)
        self.assertEqual(upstream.discussion_status(self.archive.paper_id)['state'], 'pending')
        self.assertEqual(self.statuses()['master']['state'], 'pending')

    @override_settings(ALLOW_LOCAL_GIT_REMOTES=False)
    def test_remote_validation_rejects_local_paths_helpers_and_embedded_credentials(self):
        for value in ('/tmp/repo', 'file:///tmp/repo', 'ext::sh x', '-rf', 'https://user:token@example.org/repo',
                      'https://example.org/repo?token=secret', 'http://example.org/repo', 'ssh://host/repo\ncommand', 'ssh://host/repo\x00'):
            with self.subTest(value=value), self.assertRaises(ArchiveError):
                upstream.validate_url(value)
        for value in ('git@example.org:group/paper.git', 'ssh://git@example.org/group/paper.git', 'https://example.org/group/paper.git'):
            self.assertEqual(upstream.validate_url(value), value)
