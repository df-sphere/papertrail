from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.db import transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import email_notifications as mail
from .models import AccountEmail, EmailDelivery, Membership, RoomMember, UserPreferences
from .preferences import save_preferences
from .test_staging import StagingTestBase


@override_settings(RESEND_API_KEY='synthetic-key', PAPER_EMAIL_FROM='Papertrail <notify@example.org>',
                   PAPER_PUBLIC_URL='https://papers.example.org')
class EmailTests(StagingTestBase):
    def setUp(self):
        super().setUp()
        self.bob_client = APIClient(); self.bob_client.force_login(self.bob)
        for user in (self.root, self.alice, self.bob):
            user.set_password('synthetic-password-923'); user.save()
            AccountEmail.objects.create(user=user, address=user.username + '@example.org',
                                       verified_at=timezone.now() - timedelta(minutes=5))
            save_preferences(user, {'emailNotifications': True})
        self.client.force_login(self.root)
        self.other.force_login(self.alice)
        self.bob_client.force_login(self.bob)
        self.sender = patch('workspace.email_notifications.send_resend', return_value='synthetic-id').start()
        self.addCleanup(patch.stopall)

    def post_comment(self, recipient=None, client=None, key=None, **extra):
        body = {'type': 'comment', 'body': 'Please examine this result', **extra}
        if recipient is not None: body['recipient'] = recipient
        response = (client or self.client).post(f'/api/papers/{self.pid}/discussions/', {
            'branch': 'master', 'commit_id': self.archive.head()['id'], 'command': body},
            format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def directed(self, **kwargs):
        return self.post_comment({'kind': 'user', 'id': f'human:{self.alice.pk}'}, **kwargs)

    def email_api(self, method, path='', body=None, client=None):
        return getattr(client or self.other, method)('/api/account/email/' + path, body or {}, format='json')

    def test_email_status_private_human_only_and_no_secret(self):
        self.agent.permissions = {'account': 'allowed'}
        self.agent.save(update_fields=['permissions'])
        for client in (APIClient(), self.bot):
            self.assertIn(client.get('/api/account/email/').status_code, (401, 403))
            self.assertIn(self.email_api('patch', body={'email': 'intruder@example.org'}, client=client).status_code, (401, 403))
            self.assertIn(self.email_api('delete', client=client).status_code, (401, 403))
            self.assertIn(self.email_api('post', 'verify/', {'code': '123456'}, client).status_code, (401, 403))
        data = self.other.get('/api/account/email/').json()
        self.assertEqual(data['address'], 'alice@example.org')
        self.assertNotIn('missing_configuration', data)
        self.assertNotIn('synthetic-key', str(data))
        self.assertIn('no-store', self.other.get('/api/account/email/')['Cache-Control'])

    def test_verification_change_without_password_does_not_expose_code(self):
        before = self.archive.export()
        with patch('workspace.email_views.secrets.randbelow', return_value=123456):
            response = self.email_api('patch', body={'email': 'new@example.org'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(response.json()['verified'])
        self.assertNotIn('123456', response.content.decode())
        queued = EmailDelivery.objects.get(category='verify')
        self.assertIn('123456', queued.payload['text'])
        mail.deliver_one(queued.pk)
        queued.refresh_from_db(); self.assertEqual(queued.status, 'sent'); self.assertEqual(queued.payload, {})
        self.assertEqual(self.email_api('post', 'verify/', {'code': '123456'}).status_code, 200)
        self.alice.refresh_from_db(); self.assertEqual(self.alice.email, 'new@example.org')
        self.assertTrue(self.other.get('/api/account/email/').json()['verified'])
        self.assertEqual(self.archive.export(), before)
        self.assertEqual(self.email_api('post', 'verify/', {'code': '123456'}).status_code, 400)

    def test_passwordless_email_changes_require_csrf_for_session(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.force_login(self.alice)
        csrf = browser.get('/api/session/').json()['csrf']
        for method, body in [('patch', {'email': 'csrf@example.org'}), ('delete', {})]:
            self.assertEqual(self.email_api(method, body=body, client=browser).status_code, 403)
        response = browser.patch('/api/account/email/', {'email': 'csrf@example.org'},
                                 format='json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(response.json()['verified'])

    def test_remove_without_password_invalidates_queued_delivery(self):
        self.directed()
        queued = EmailDelivery.objects.get(user=self.alice)
        self.assertEqual(self.email_api('delete').status_code, 200)
        row = AccountEmail.objects.get(user=self.alice)
        self.assertEqual(row.address, '')
        self.assertIsNone(row.verified_at)
        self.assertNotEqual(row.version, queued.email_version)
        mail.deliver_one(queued.pk)
        queued.refresh_from_db()
        self.assertEqual(queued.status, 'cancelled')
        self.sender.assert_not_called()
        self.assertEqual(AccountEmail.objects.get(user=self.root).address, 'root@example.org')

    def test_verification_cooldown_attempt_limit_expiration_and_account_isolation(self):
        account = AccountEmail.objects.get(user=self.alice); account.verified_at = None; account.save()
        with patch('workspace.email_views.secrets.randbelow', return_value=123456):
            self.assertEqual(self.email_api('post', 'resend/').status_code, 200)
        self.assertEqual(self.email_api('post', 'resend/').status_code, 400)
        self.assertEqual(self.email_api('post', 'verify/', {'code': '123456'}, self.bob_client).status_code, 400)
        for _ in range(5):
            self.assertEqual(self.email_api('post', 'verify/', {'code': '000000'}).status_code, 400)
        self.assertEqual(self.email_api('post', 'verify/', {'code': '123456'}).status_code, 400)
        account.refresh_from_db(); self.assertEqual(account.failed_attempts, 5)
        account.failed_attempts = 0; account.expires_at = timezone.now() - timedelta(seconds=1); account.save()
        self.assertEqual(self.email_api('post', 'verify/', {'code': '123456'}).status_code, 400)

    @override_settings(RESEND_API_KEY='')
    def test_missing_configuration_allows_saving_address_without_sending(self):
        response = self.email_api('patch', body={'email': 'later@example.org'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['configured']); self.assertFalse(response.json()['verified'])
        self.assertFalse(EmailDelivery.objects.exists())
        self.assertEqual(self.email_api('post', 'resend/').status_code, 400)
        self.assertEqual(self.client.get('/api/account/email/').json()['missing_configuration'], ['RESEND_API_KEY'])
        self.sender.assert_not_called()

    def test_directed_comments_deduplicate_retries_and_exclude_self(self):
        key = str(uuid4()); before = self.archive.head()['id']
        self.directed(key=key); self.directed(key=key)
        rows = EmailDelivery.objects.all(); self.assertEqual(rows.count(), 1)
        row = rows.get(); self.assertEqual(row.user_id, self.alice.pk)
        self.directed(client=self.other)
        self.assertEqual(rows.count(), 1)
        mail.deliver_one(row.pk); mail.deliver_one(row.pk)
        self.sender.assert_called_once()
        payload, key = self.sender.call_args.args
        self.assertIn('pending=', payload['text'])
        self.assertIn('focus=', payload['text'])
        self.assertNotIn('Please examine', payload['text'])
        self.assertEqual(self.archive.head()['id'], before)

    def test_general_comments_are_separate_opt_in_and_skip_author(self):
        self.post_comment(); self.assertFalse(EmailDelivery.objects.exists())
        for user in (self.root, self.alice, self.bob):
            save_preferences(user, {'emailGeneralComments': True})
        self.post_comment()
        self.assertEqual(set(EmailDelivery.objects.values_list('user_id', flat=True)), {self.alice.pk, self.bob.pk})
        self.assertEqual(set(EmailDelivery.objects.values_list('category', flat=True)), {'general'})

    def test_owned_agent_receives_human_owner_notification(self):
        self.post_comment({'kind': 'agent', 'id': 'agent:' + str(self.agent.pk)}, client=self.other)
        row = EmailDelivery.objects.get()
        self.assertEqual(row.user_id, self.root.pk)
        mail.deliver_one(row.pk); self.sender.assert_called_once()

    def test_disabled_preferences_unverified_email_and_rollback_do_not_enqueue(self):
        save_preferences(self.alice, {'emailComments': False}); self.directed()
        self.assertFalse(EmailDelivery.objects.exists())
        save_preferences(self.alice, {'emailComments': True, 'emailNotifications': False}); self.directed()
        self.assertFalse(EmailDelivery.objects.exists())
        save_preferences(self.alice, {'emailNotifications': True})
        AccountEmail.objects.filter(user=self.alice).update(verified_at=None); self.directed()
        self.assertFalse(EmailDelivery.objects.exists())
        AccountEmail.objects.filter(user=self.alice).update(verified_at=timezone.now())
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.directed(); raise RuntimeError('rollback')
        self.assertFalse(EmailDelivery.objects.exists())

    def test_all_queued_alerts_recheck_preferences_address_and_access(self):
        for change in ('disabled', 'removed', 'address'):
            save_preferences(self.alice, {'emailNotifications': True})
            Membership.objects.get_or_create(user=self.alice, paper_id=self.pid, defaults={'role': 'reviewer'})
            self.directed(); row = EmailDelivery.objects.order_by('-created_at').first()
            if change == 'disabled': save_preferences(self.alice, {'emailNotifications': False})
            if change == 'removed': Membership.objects.filter(user=self.alice, paper_id=self.pid).delete()
            if change == 'address': AccountEmail.objects.filter(user=self.alice).update(version=uuid4())
            mail.deliver_one(row.pk); row.refresh_from_db(); self.assertEqual(row.status, 'cancelled')
        self.sender.assert_not_called()

    def test_resolved_comments_do_not_send_pending_email(self):
        result = self.directed()
        self.post_comment(type='resolve', id=result['event']['thread']['id'], resolved=True)
        row = EmailDelivery.objects.get(); mail.deliver_one(row.pk)
        row.refresh_from_db(); self.assertEqual(row.status, 'cancelled')
        self.sender.assert_not_called()

    def test_disabling_then_reenabling_does_not_revive_cancelled_alerts(self):
        self.directed(); row = EmailDelivery.objects.get()
        save_preferences(self.alice, {'emailNotifications': False})
        save_preferences(self.alice, {'emailNotifications': True})
        mail.deliver_one(row.pk)
        row.refresh_from_db(); self.assertEqual(row.status, 'cancelled')
        self.sender.assert_not_called()

    def test_chat_only_mentions_and_room_members_with_access_rechecked(self):
        base = f'/api/papers/{self.pid}/rooms/'
        room = self.client.post(base, {'title': 'Private methods', 'description': 'Discuss methods',
            'member_ids': [str(self.alice.pk)]}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(room.status_code, 201, room.content)
        prefix = base + room.json()['id'] + '/'
        for body in ('Hello everyone', '@alice check this'):
            response = self.client.post(prefix + 'messages/', {'body': body}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(response.status_code, 201, response.content)
        row = EmailDelivery.objects.get(); self.assertEqual(row.user_id, self.alice.pk); self.assertEqual(row.category, 'chat')
        RoomMember.objects.filter(room_id=room.json()['id'], user=self.alice).delete()
        mail.deliver_one(row.pk); row.refresh_from_db(); self.assertEqual(row.status, 'cancelled')
        self.sender.assert_not_called()

    def test_review_tasks_discovered_once_only_when_ready_and_not_after_resolution(self):
        row = self.create()
        mail.discover_tasks(); self.assertFalse(EmailDelivery.objects.exists())
        response = self.action(row, 'submit'); self.assertEqual(response.status_code, 200, response.content)
        mail.discover_tasks(); mail.discover_tasks()
        delivery = EmailDelivery.objects.get(category='task'); self.assertEqual(delivery.user_id, self.root.pk)
        mail.deliver_one(delivery.pk); self.sender.assert_called_once()
        self.assertIn('staging=', self.sender.call_args.args[0]['text'])
        mail.discover_tasks(); self.assertEqual(EmailDelivery.objects.count(), 1)

    def test_task_discovery_ignores_old_tasks_and_disabled_categories(self):
        row = self.action(self.create(), 'submit').json()
        save_preferences(self.root, {'emailTasks': False}); mail.discover_tasks()
        self.assertFalse(EmailDelivery.objects.exists())
        save_preferences(self.root, {'emailTasks': True})
        UserPreferences.objects.filter(user=self.root).update(email_enabled_at=timezone.now() + timedelta(seconds=1))
        mail.discover_tasks(); self.assertFalse(EmailDelivery.objects.exists())

    def test_new_merge_review_notifies_owner_before_validation(self):
        base = f'/api/papers/{self.pid}/'
        fork = self.client.post(base + 'branches/', {'name': 'review-source', 'from_branch': 'master',
            'base_commit': self.first['id'], 'expected_head': self.first['id'], 'note': 'Synthetic merge source'},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code, 201, fork.content)
        response = self.bot.post(base + 'staging/', {'title': 'Review this merge', 'branch': 'master',
            'expected_head': self.first['id'], 'merge_source_branch': 'review-source',
            'expected_source': fork.json()['id'], 'review_first': True},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['status'], 'draft')
        mail.discover_tasks(); mail.discover_tasks()
        row = EmailDelivery.objects.get(category='task')
        self.assertEqual(row.user_id, self.root.pk)
        self.assertEqual(row.reference['item_id'], 'merge:' + response.json()['id'])

    def test_retry_freezes_payload_and_key_and_preserves_event_on_network_error(self):
        self.directed(); row = EmailDelivery.objects.get()
        self.sender.side_effect = [mail.DeliveryError('temporary', True), 'accepted']
        mail.deliver_one(row.pk); row.refresh_from_db()
        self.assertEqual(row.status, 'pending'); self.assertEqual(row.attempts, 1)
        first = self.sender.call_args.args
        EmailDelivery.objects.filter(pk=row.pk).update(next_attempt_at=timezone.now())
        with override_settings(PAPER_EMAIL_FROM='Changed <other@example.org>'):
            mail.deliver_one(row.pk)
        self.assertEqual(self.sender.call_args.args, first)
        row.refresh_from_db(); self.assertEqual(row.status, 'sent'); self.assertEqual(row.attempts, 2)

    def test_expired_idempotency_window_never_blindly_replays_uncertain_send(self):
        self.directed(); row = EmailDelivery.objects.get()
        EmailDelivery.objects.filter(pk=row.pk).update(first_attempt_at=timezone.now() - timedelta(hours=24))
        mail.deliver_one(row.pk); row.refresh_from_db()
        self.assertEqual(row.status, 'uncertain'); self.sender.assert_not_called()

    def test_active_claim_excludes_other_worker_and_expired_claim_recovers(self):
        self.directed(); row = EmailDelivery.objects.get()
        EmailDelivery.objects.filter(pk=row.pk).update(status='sending', lease=uuid4(), leased_until=timezone.now() + timedelta(minutes=1))
        self.assertFalse(mail.deliver_one(row.pk)); self.sender.assert_not_called()
        EmailDelivery.objects.filter(pk=row.pk).update(leased_until=timezone.now() - timedelta(seconds=1))
        self.assertTrue(mail.deliver_one(row.pk)); self.sender.assert_called_once()

    def test_email_links_paginate_to_requested_item_and_keep_permissions(self):
        result = self.directed(); thread = result['event']['thread']['id']
        response = self.other.get(f'/api/papers/{self.pid}/pending/?focus={thread}')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item.get('thread_id') == thread for item in response.json()['items']))
        Membership.objects.filter(user=self.alice, paper_id=self.pid).delete()
        self.assertEqual(self.other.get(f'/api/papers/{self.pid}/pending/?focus={thread}').status_code, 404)

    def test_configuration_rejects_unsafe_destinations(self):
        for url in ('javascript:alert(1)', 'https://user:secret@example.org', 'https://example.org/?key=secret', 'http://example.org'):
            with override_settings(PAPER_PUBLIC_URL=url):
                self.assertFalse(mail.configuration()['configured'])
        with override_settings(DEBUG=True, PAPER_PUBLIC_URL='http://127.0.0.1:8766'):
            self.assertTrue(mail.configuration()['configured'])


from django.test import SimpleTestCase
from urllib.error import HTTPError, URLError
import io


@override_settings(RESEND_API_KEY='synthetic-private-key', PAPER_EMAIL_FROM='notify@example.org',
                   PAPER_PUBLIC_URL='https://papers.example.org')
class ResendTransportTests(SimpleTestCase):
    def test_transport_uses_fixed_https_endpoint_auth_and_stable_idempotency_header(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"id":"accepted-id"}'
        with patch('workspace.email_notifications.urlopen', return_value=response) as network:
            self.assertEqual(mail.send_resend({'to': ['reader@example.org'], 'text': 'hello'}, 'stable-key'), 'accepted-id')
        request = network.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.resend.com/emails')
        self.assertEqual(request.get_header('Idempotency-key'), 'stable-key')
        self.assertEqual(request.get_header('Authorization'), 'Bearer synthetic-private-key')
        self.assertEqual(network.call_args.kwargs['timeout'], 15)

    def test_rate_limit_and_network_errors_are_retryable_without_disclosing_responses(self):
        cases = [HTTPError('https://api.resend.com/emails', 429, 'quota', {'Retry-After': '90'}, io.BytesIO(b'secret')),
                 URLError('sensitive host diagnostics')]
        for error in cases:
            with patch('workspace.email_notifications.urlopen', side_effect=error):
                with self.assertRaises(mail.DeliveryError) as raised:
                    mail.send_resend({}, 'key')
            self.assertTrue(raised.exception.retryable)
            self.assertNotIn('secret', str(raised.exception))
            self.assertNotIn('sensitive', str(raised.exception))

    def test_sender_configuration_failure_is_visible_and_not_retried_forever(self):
        error = HTTPError('https://api.resend.com/emails', 403, 'sender', {}, io.BytesIO(b'secret'))
        with patch('workspace.email_notifications.urlopen', side_effect=error):
            with self.assertRaises(mail.DeliveryError) as raised:
                mail.send_resend({}, 'key')
        self.assertFalse(raised.exception.retryable)
        self.assertIn('administrator', str(raised.exception))


class EmailConfigurationTests(SimpleTestCase):
    def test_status_and_private_pipe_never_expose_key(self):
        import os
        import json
        import tempfile
        from pathlib import Path
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as directory, override_settings(RUNTIME=Path(directory)), patch.dict(os.environ, {}, clear=True):
            output = io.StringIO()
            with patch('sys.stdin', io.StringIO('isolated-pipe-test-key\n')), patch('getpass.getpass') as prompt:
                call_command('configure_email', sender='notify@example.org', url='https://papers.example.org', key_stdin=True, stdout=output)
                prompt.assert_not_called()
            self.assertNotIn('isolated-pipe-test-key', output.getvalue())
            path = Path(directory) / 'email-sender.json'
            self.assertEqual(json.loads(path.read_text())['RESEND_API_KEY'], 'isolated-pipe-test-key')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            output = io.StringIO()
            call_command('configure_email', status=True, stdout=output)
            self.assertEqual(set(json.loads(output.getvalue())), {'configured', 'missing'})
            self.assertNotIn('isolated-pipe-test-key', output.getvalue())
            before = path.read_bytes()
            for value in ('', 'invalid key', 'x' * 1001):
                with patch('sys.stdin', io.StringIO(value + '\n')), self.assertRaises(CommandError):
                    call_command('configure_email', sender='notify@example.org', url='https://papers.example.org', key_stdin=True)
                self.assertEqual(path.read_bytes(), before)

    def test_missing_terminal_does_not_echo_key_or_save_file(self):
        import getpass
        import tempfile
        import warnings
        from pathlib import Path
        from django.core.management import call_command
        from django.core.management.base import CommandError
        def unsafe(*args):
            warnings.warn('terminal unavailable', getpass.GetPassWarning)
        with tempfile.TemporaryDirectory() as directory, override_settings(RUNTIME=Path(directory)), patch('getpass.getpass', side_effect=unsafe):
            with self.assertRaisesRegex(CommandError, 'private terminal'):
                call_command('configure_email', sender='notify@example.org', url='https://papers.example.org')
            self.assertFalse((Path(directory) / 'email-sender.json').exists())

    def test_private_configuration_and_environment_precedence(self):
        import os
        import json
        import tempfile
        from pathlib import Path
        from config.email_settings import load_email_settings
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / 'email-sender.json'
            self.assertEqual(load_email_settings(directory)['RESEND_API_KEY'], '')
            path.write_text(json.dumps({'RESEND_API_KEY': 'private-test-key', 'PAPER_EMAIL_FROM': 'notify@example.org'}))
            path.chmod(0o600)
            self.assertEqual(load_email_settings(directory)['RESEND_API_KEY'], 'private-test-key')
            with patch.dict(os.environ, {'RESEND_API_KEY': 'override-key'}):
                self.assertEqual(load_email_settings(directory)['RESEND_API_KEY'], 'override-key')
            path.chmod(0o644)
            with self.assertRaisesRegex(RuntimeError, 'permissions 0600'):
                load_email_settings(directory)
            path.chmod(0o600); path.write_text('private-test-key malformed')
            with self.assertRaises(RuntimeError) as raised:
                load_email_settings(directory)
            self.assertNotIn('private-test-key', str(raised.exception))

    def test_setup_command_saves_secret_privately_without_network_or_output(self):
        import os
        import json
        import tempfile
        from pathlib import Path
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as directory, override_settings(RUNTIME=Path(directory)), patch.dict(os.environ, {}, clear=True):
            output = io.StringIO()
            with patch('getpass.getpass', return_value='private-test-key'), patch('workspace.email_notifications.urlopen') as network:
                call_command('configure_email', sender='notify@example.org', url='https://papers.example.org', stdout=output)
                network.assert_not_called()
            path = Path(directory) / 'email-sender.json'
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(path.read_text())['RESEND_API_KEY'], 'private-test-key')
            self.assertNotIn('private-test-key', output.getvalue())
            before = path.read_bytes()
            with patch('getpass.getpass', return_value=''):
                with self.assertRaises(CommandError):
                    call_command('configure_email', sender='notify@example.org', url='https://papers.example.org')
            self.assertEqual(path.read_bytes(), before)
