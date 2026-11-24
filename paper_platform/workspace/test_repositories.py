import base64
import json
from pathlib import Path
import subprocess
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .archive import Archive, fingerprint, immutable_write
from .auth import issue_agent
from .models import Membership, PaperUpstream
from .tests import RuntimeMixin
from . import upstream
from .papers import INVALID_FORMAT


@override_settings(ALLOW_LOCAL_GIT_REMOTES=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RepositoryTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.root = get_user_model().objects.create_superuser('root', password='test-password')
        self.alice = get_user_model().objects.create_user('alice')
        self.client = APIClient(); self.client.force_login(self.root)
        self.remote = Path(self.temp.name) / 'remote.git'
        subprocess.run(['git', 'init', '--bare', str(self.remote)], check=True, capture_output=True)
        self.data = {'id': str(uuid4()), 'title': 'A new paper', 'git_url': str(self.remote)}
        self.key = str(uuid4())

    def add(self, **changes):
        return self.client.post('/api/papers/', {**self.data, **changes}, format='json', HTTP_IDEMPOTENCY_KEY=self.key)

    def test_empty_repository_creates_editable_workspace_and_idempotent_retry(self):
        response = self.add()
        self.assertEqual(response.status_code, 201, response.content)
        record = response.json()
        self.assertEqual(record['state']['title'], 'A new paper')
        self.assertIsNone(record['state']['manuscript'])
        self.assertEqual(self.add().json()['id'], record['id'])
        self.assertEqual(self.add(title='Different retry').status_code, 409)
        self.assertEqual(len(Archive(record['paper_id']).records()), 1)
        self.assertEqual(Membership.objects.get(paper_id=record['paper_id']).user, self.root)
        self.assertEqual(upstream.run_due(), 1)
        self.assertEqual(upstream.branch_statuses(Archive(record['paper_id']), [record])['master']['state'], 'synchronized')

    def test_only_human_root_can_add_and_remove(self):
        paper = self.add().json()
        for user in (self.alice, get_user_model().objects.create_superuser('admin')):
            self.client.force_login(user)
            self.assertEqual(self.add().status_code, 403)
            self.assertEqual(self.client.delete(f'/api/papers/{paper["paper_id"]}/').status_code, 403)
        agent, token = issue_agent(self.root, 'Root agent', [paper['paper_id']])
        self.client = APIClient(); self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        self.assertEqual(self.add().status_code, 403)
        self.assertEqual(self.client.delete(f'/api/papers/{paper["paper_id"]}/').status_code, 403)

    def test_nonempty_unrecognized_repository_rejected_without_registration(self):
        repo = self.remote
        blob = subprocess.check_output(['git', '--git-dir', str(repo), 'hash-object', '-w', '--stdin'], input=b'A plain LaTeX repo')
        tree = subprocess.check_output(['git', '--git-dir', str(repo), 'mktree'], input=b'100644 blob '+blob.strip()+b'\tpaper.tex\n')
        commit = upstream.repository_command(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit-tree', tree.decode().strip(), data=b'Existing paper\n').decode().strip()
        upstream.repository_command(repo, 'update-ref', 'refs/heads/master', commit)
        response = self.add()
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['detail'], INVALID_FORMAT)
        self.assertFalse(PaperUpstream.objects.exists())
        self.assertFalse(Membership.objects.exists())
        self.assertEqual(upstream.repository_command(repo, 'rev-parse', 'refs/heads/master').decode().strip(), commit)

    def make_existing_repository(self):
        record = self.seed_paper(self.alice, str(uuid4()), 'An existing Papertrail paper')
        archive = Archive(record['paper_id'])
        data = b'%PDF-1.4\nretained figure\n%%EOF'
        digest = fingerprint(data)
        immutable_write(archive.path / 'artifacts' / digest, data)
        record = archive.publish(record['id'], str(uuid4()), record['actor'], 'PDF',
            {'type': 'manuscript', 'artifact': {'sha256': digest, 'size': len(data), 'name': 'figure.pdf', 'media_type': 'application/pdf'}})
        fork = archive.fork('draft/alice', record['id'], 'master', record['id'], record['actor'], 'Working paper', str(uuid4()))
        archive.publish(fork['id'], str(uuid4()), record['actor'], 'Comment', {'type': 'comment', 'body': 'Keep the author and comment'}, branch='draft/alice')
        upstream.configure(archive, str(self.remote)); upstream.run_due()
        bundle = archive.export()
        # Simulate another installation with coincident local user IDs. Accounts
        # remain here while the archive location and registrations are separate.
        PaperUpstream.objects.all().delete(); Membership.objects.all().delete()
        self.override_import = override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'import-common', PRIVATE_ROOT=Path(self.temp.name)/'import-private')
        self.override_import.enable(); self.addCleanup(self.override_import.disable)
        return bundle

    def test_import_restores_all_history_files_and_branch_refs_then_can_push(self):
        bundle = self.make_existing_repository()
        response = self.add()
        self.assertEqual(response.status_code, 201, response.content)
        archive = Archive(bundle['paper_id'])
        self.assertEqual(archive.export(), bundle)
        self.assertEqual(response.json()['state']['title'], 'An existing Papertrail paper')
        self.assertEqual(list(Membership.objects.values_list('user_id', flat=True)), [self.root.pk])
        upstream.run_due()
        self.assertTrue(all(s['state']=='synchronized' for s in upstream.branch_statuses(archive, archive.records()).values()))
        # Root can continue master without changing any imported commit.
        record = archive.head()
        response = self.client.post(f'/api/papers/{archive.paper_id}/changes/', {
            'expected_head': record['id'], 'branch': 'master', 'note': 'Continue paper',
            'command': {'type': 'metadata', 'title': 'Continued paper'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        upstream.run_due()
        self.assertEqual(archive.records()[:len(bundle['records'])], bundle['records'])
        self.assertEqual(upstream.branch_statuses(archive, archive.records())['master']['state'], 'synchronized')

    def test_imported_user_ids_do_not_grant_branch_ownership_but_comments_and_new_branches_work(self):
        bundle = self.make_existing_repository(); self.add()
        pid = bundle['paper_id']; archive = Archive(pid)
        Membership.objects.create(paper_id=pid, user=self.alice, role='editor')
        self.client.force_login(self.alice)
        branches = self.client.get(f'/api/papers/{pid}/branches/').json()
        self.assertFalse(next(b for b in branches if b['name']=='draft/alice')['can_edit'])
        payload = {'branch': 'draft/alice', 'expected_head': archive.head('draft/alice')['id'], 'note': 'New edit'}
        path = f'/api/papers/{pid}/changes/'
        response = self.client.post(path, {**payload, 'command': {'type': 'metadata', 'title': 'Forged owner'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 403, response.content)
        response = self.client.post(path, {**payload, 'command': {'type': 'comment', 'body': 'A local participant'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        head = archive.head('draft/alice')
        response = self.client.post(f'/api/papers/{pid}/branches/', {'name':'draft/local', 'from_branch':'draft/alice', 'base_commit':head['id'], 'expected_head':head['id'], 'note':'Local work'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 201, response.content)
        response = self.client.post(path, {'branch':'draft/local', 'expected_head':response.json()['id'], 'note':'Local title', 'command':{'type':'metadata','title':'My paper'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)

    def test_missing_artifact_rejects_import_without_publishing_partial_paper(self):
        bundle = self.make_existing_repository()
        original = upstream.repository_command
        def omit_blob(repo, *args, **kwargs):
            if args[:2] == ('cat-file', 'blob'):
                value = original(repo, *args, **kwargs)
                if value.startswith(b'%PDF'): return b'corrupt file'
                return value
            return original(repo, *args, **kwargs)
        with patch('workspace.papers.repository_command', side_effect=omit_blob):
            response = self.add()
        self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(Archive(bundle['paper_id']).path.exists())
        self.assertFalse(Membership.objects.exists())

    def test_git_reconstruction_failure_is_a_format_error_not_a_server_error(self):
        self.make_existing_repository()
        with patch('workspace.papers.Archive.restore_bundle', side_effect=subprocess.CalledProcessError(128, 'git commit-tree')):
            response = self.add()
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['detail'], INVALID_FORMAT)
        self.assertFalse(PaperUpstream.objects.exists())

    def test_remove_hides_paper_stops_pushes_and_preserves_upstream_and_history(self):
        record = self.add().json(); archive = Archive(record['paper_id'])
        upstream.run_due()
        local, remote = archive.export(), upstream.remote_heads(archive, str(self.remote))
        response = self.client.delete(f'/api/papers/{archive.paper_id}/')
        self.assertEqual(response.status_code, 204, response.content)
        self.assertEqual(self.client.get('/api/papers/').json(), [])
        self.assertEqual(self.client.get(f'/api/papers/{archive.paper_id}/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/papers/{archive.paper_id}/branches/').status_code, 404)
        self.assertEqual(upstream.run_due(force=True), 0)
        self.assertEqual(archive.export(), local)
        self.assertEqual(upstream.remote_heads(archive, str(self.remote)), remote)
        self.key = str(uuid4())
        self.assertEqual(self.add().status_code, 201)
        self.assertEqual(self.client.get('/api/papers/').json()[0]['id'], archive.paper_id)

    def test_duplicate_url_and_unsupported_urls_fail_cleanly(self):
        self.assertEqual(self.add().status_code, 201)
        self.key = str(uuid4())
        self.assertEqual(self.add(id=str(uuid4())).status_code, 409)
        for url in ('', 'https://example.org/repo.git', 'file:///tmp/repo', 'ext::whoami'):
            self.assertEqual(self.add(git_url=url).status_code, 400)

    def test_clone_failure_does_not_leave_registration(self):
        response = self.add(git_url=str(Path(self.temp.name)/'missing.git'))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('Could not clone', response.json()['detail'])
        self.assertFalse(PaperUpstream.objects.exists())
        self.assertFalse(Membership.objects.exists())
