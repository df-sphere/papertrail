import json
import os
from pathlib import Path
import shlex
import subprocess
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .archive import Archive, ArchiveError
from .auth import issue_agent
from .models import Membership, PaperUpstream, RepositorySSHKey
from .ssh_keys import generate_key, identity_path, public_metadata, select_key, ssh_environment
from .tests import RuntimeMixin
from . import upstream
from ssh_test_server import GitSSHServer


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SSHKeyTests(RuntimeMixin, TestCase):
    keys_url = '/api/account/ssh-keys/'
    connection_url = '/api/account/repository-connection/'

    def setUp(self):
        super().setUp()
        self.root = get_user_model().objects.create_superuser('root')
        self.alice = get_user_model().objects.create_user('alice')
        self.client = APIClient(); self.client.force_login(self.root)
        self.url = 'git@example.invalid:team/paper.git'

    def generate(self, url=None):
        response = self.client.post(self.keys_url, {'git_url': url or self.url}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def test_generation_retries_reuse_the_same_key_without_exposing_private_material(self):
        result = self.generate()
        key = RepositorySSHKey.objects.get(pk=result['id'])
        path = identity_path(key)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.parent.parent.stat().st_mode & 0o777, 0o700)
        public = subprocess.check_output(['ssh-keygen', '-y', '-f', str(path)]).decode().strip()
        self.assertTrue(result['public_key'].startswith(public))
        fingerprint = subprocess.check_output(['ssh-keygen', '-lf', str(path)+'.pub']).decode().split()[1]
        self.assertEqual(result['fingerprint'], fingerprint)
        self.assertEqual(self.generate()['id'], result['id'])
        self.assertEqual(RepositorySSHKey.objects.count(), 1)
        listed = self.client.get(self.keys_url)
        self.assertNotIn(b'PRIVATE KEY', listed.content)
        self.assertNotIn(str(path).encode(), listed.content)
        self.assertEqual(listed.json()[0]['public_key'], result['public_key'])
        self.assertFalse(PaperUpstream.objects.exists())
        self.assertFalse(Membership.objects.exists())

    def test_only_human_root_can_generate_list_or_test_keys(self):
        for user in (self.alice, get_user_model().objects.create_superuser('admin')):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.keys_url).status_code, 403)
            self.assertEqual(self.client.post(self.keys_url, {'git_url':self.url}, format='json').status_code, 403)
            self.assertEqual(self.client.post(self.connection_url, {'git_url':self.url}, format='json').status_code, 403)
        _, token = issue_agent(self.root, 'Root agent', [])
        self.client = APIClient(); self.client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.client.get(self.keys_url).status_code, 403)
        self.assertEqual(self.client.post(self.keys_url, {'git_url':self.url}, format='json').status_code, 403)
        self.assertFalse(RepositorySSHKey.objects.exists())

    def test_keys_are_bound_to_their_repository_and_generation_never_contacts_git(self):
        with patch('workspace.upstream.repository_command', side_effect=AssertionError('No network during generation')):
            first = self.generate()
            second = self.generate('git@example.invalid:team/other.git')
        self.assertNotEqual(first['public_key'], second['public_key'])
        with self.assertRaises(ArchiveError):
            select_key(first['id'], second['git_url'])
        with patch('workspace.papers.repository_command', side_effect=AssertionError('Reject before clone')):
            response = self.client.post('/api/papers/', {'id':str(uuid4()),'git_url':second['git_url'],'ssh_key_id':first['id']},
                format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 400)

    def test_managed_ssh_uses_only_selected_key_and_requires_host_verification(self):
        key = generate_key(self.url)
        with override_settings(SSH_KNOWN_HOSTS_FILE=Path(self.temp.name)/'known hosts'):
            env = ssh_environment(key)
        options = subprocess.check_output([*shlex.split(env['GIT_SSH_COMMAND']), '-G', 'example.invalid'], stderr=subprocess.DEVNULL).decode()
        self.assertIn('identitiesonly yes', options)
        self.assertIn('identityagent none', options)
        self.assertIn('stricthostkeychecking true', options)
        identities = [line for line in options.splitlines() if line.startswith('identityfile ')]
        self.assertEqual(identities, ['identityfile ' + str(identity_path(key))])
        self.assertIn('userknownhostsfile '+str(Path(self.temp.name)/'known hosts'), options)

    def test_missing_permissive_or_symlink_key_cannot_fall_back_to_personal_credentials(self):
        key = generate_key(self.url)
        path = identity_path(key)
        path.chmod(0o644)
        with self.assertRaises(ArchiveError): identity_path(key)
        path.chmod(0o600)
        original = path.with_name('original'); path.rename(original)
        path.symlink_to(original)
        with self.assertRaises(ArchiveError): identity_path(key)
        path.unlink()
        with patch('workspace.upstream.subprocess.run', side_effect=AssertionError('No fallback')):
            with self.assertRaises(upstream.PushError): upstream.repository_command(None, 'ls-remote', self.url, ssh_key=key)

    def test_invalid_url_and_injected_private_key_input_are_rejected(self):
        for value in ('', 'https://example.invalid/repo', '-x', 'ssh://host/repo\x00'):
            response=self.client.post(self.keys_url, {'git_url':value}, format='json')
            self.assertEqual(response.status_code, 400, response.content)
        response=self.client.post(self.keys_url, {'git_url':self.url,'private_key':'not accepted'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(RepositorySSHKey.objects.exists())

    def test_keygen_failure_leaves_no_database_registration(self):
        with patch('workspace.ssh_keys.subprocess.run', side_effect=subprocess.TimeoutExpired('ssh-keygen', 15)):
            response = self.client.post(self.keys_url, {'git_url':self.url}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(RepositorySSHKey.objects.exists())

    def test_connection_failures_are_actionable_and_test_uses_no_write_commands(self):
        key = generate_key(self.url)
        for stderr, expected in [(b'Permission denied (publickey)', 'SSH authentication failed'),
                                 (b'Host key verification failed.', 'SSH host verification failed')]:
            with patch('workspace.upstream.subprocess.run', return_value=subprocess.CompletedProcess([], 128, b'', stderr)) as command:
                response = self.client.post(self.connection_url, {'git_url':self.url,'ssh_key_id':str(key.pk)}, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()['ok'])
            self.assertIn(expected, response.json()['message'])
            self.assertIn('ls-remote', command.call_args.args[0])
            self.assertNotIn('push', command.call_args.args[0])
        key.refresh_from_db(); self.assertFalse(key.last_test_ok)
        self.assertFalse(PaperUpstream.objects.exists())

    def test_real_ssh_authorization_clone_save_and_background_push(self):
        server = GitSSHServer(Path(self.temp.name)/'ssh-fixture')
        self.addCleanup(server.stop)
        server.start()
        with override_settings(SSH_KNOWN_HOSTS_FILE=server.known_hosts):
            metadata = self.generate(server.url)
            test_data = {'git_url':server.url,'ssh_key_id':metadata['id']}
            denied = self.client.post(self.connection_url, test_data, format='json')
            self.assertFalse(denied.json()['ok'], denied.content)
            server.authorize(metadata['public_key'])
            accepted = self.client.post(self.connection_url, test_data, format='json')
            self.assertTrue(accepted.json()['ok'], accepted.content)
            self.assertIn('first push', accepted.json()['message'])
            known = server.known_hosts.read_text()
            server.known_hosts.write_text('')
            untrusted = self.client.post(self.connection_url, test_data, format='json')
            self.assertFalse(untrusted.json()['ok'])
            self.assertIn('SSH host verification failed', untrusted.json()['message'])
            self.assertEqual(server.known_hosts.read_text(), '')
            server.known_hosts.write_text(known)
            self.assertEqual(subprocess.check_output(['git','--git-dir',str(server.repo),'for-each-ref']), b'')
            response = self.client.post('/api/papers/', {**test_data,'id':str(uuid4()),'title':'Private SSH paper'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(response.status_code, 201, response.content)
            record = response.json(); archive = Archive(record['paper_id'])
            self.assertEqual(str(PaperUpstream.objects.get(paper_id=archive.paper_id).ssh_key_id), metadata['id'])
            self.assertEqual(self.client.get('/api/papers/').json()[0]['ssh_key_id'], metadata['id'])
            Membership.objects.create(paper_id=archive.paper_id, user=self.alice, role='editor')
            participant = APIClient(); participant.force_login(self.alice)
            self.assertNotIn('ssh_key_id', participant.get('/api/papers/').json()[0])
            self.assertNotIn('git_url', participant.get('/api/papers/').json()[0])
            upstream.run_due()
            self.assertEqual(upstream.branch_statuses(archive, archive.records())['master']['state'], 'synchronized')
            saved = self.client.post(f'/api/papers/{archive.paper_id}/changes/', {'expected_head':record['id'],'note':'Private review', 'command':{'type':'comment','body':'SSH test'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(saved.status_code, 200, saved.content)
            upstream.run_due()
            remote = subprocess.check_output(['git','--git-dir',str(server.repo),'rev-parse','master']).decode().strip()
            self.assertEqual(remote, record['git_commit'])
            self.assertEqual(upstream.discussion_status(archive.paper_id)['state'], 'synchronized')
            bundle = archive.export()
            self.assertNotIn('PRIVATE KEY', json.dumps(bundle))
            self.assertNotIn(metadata['public_key'], json.dumps(bundle))
            server.authorize('')
            upstream.run_due(force=True)
            self.assertEqual(upstream.branch_statuses(archive, archive.records())['master']['state'], 'failed')
            self.assertEqual(archive.export(), bundle)
