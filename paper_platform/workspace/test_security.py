from datetime import timedelta
import io
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from .auth import issue_agent
from .models import LoginAttempt


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SecurityTests(TestCase):
    def bootstrap(self, password='A-long-random-passphrase-963!8', **options):
        output = io.StringIO()
        with patch('sys.stdin', io.StringIO(password + '\n')):
            call_command('bootstrap_root', password_stdin=True, stdout=output, **options)
        self.assertNotIn(password, output.getvalue())
        return get_user_model().objects.get(username='root')

    def test_bootstrap_idempotent_and_never_replaces_root_password(self):
        root = self.bootstrap()
        original = root.password
        self.bootstrap('Different-valid-passphrase-847!9')
        root.refresh_from_db()
        self.assertEqual(root.password, original)
        self.assertEqual(root.first_name, 'root')
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_bootstrap_rejects_unrelated_accounts_and_weak_passwords(self):
        for password in ('short', '824673853247329823', 'x' * 1001):
            with self.subTest(length=len(password)), self.assertRaises(CommandError): self.bootstrap(password)
        get_user_model().objects.create_user('someone')
        with self.assertRaisesRegex(CommandError, 'empty'): self.bootstrap()

    def test_recovery_revokes_agents_and_other_sessions(self):
        root = self.bootstrap()
        agent, token = issue_agent(root, 'Old helper', [])
        browser = APIClient(); browser.force_login(root)
        self.bootstrap('Replacement-long-passphrase-683!2', reset_password=True)
        agent.refresh_from_db()
        self.assertFalse(agent.active)
        self.assertIsNotNone(agent.revoked_at)
        self.assertIsNone(browser.get('/api/session/').json()['user'])

    def test_malformed_passwords_are_rejected_without_truncation(self):
        client = APIClient()
        for value in ('x' * 1001, 42, {}, []):
            response = client.post('/api/login/', {'username': 'root', 'password': value}, format='json')
            self.assertEqual(response.status_code, 400)
        root = self.bootstrap(); client.force_login(root)
        for value in (42, {}, [], 'x' * 1001):
            response = client.patch('/api/account/', {'current_password': 'A-long-random-passphrase-963!8', 'password': value}, format='json')
            self.assertEqual(response.status_code, 400)

    def test_address_limit_stops_username_spraying_and_has_retry_after(self):
        client = APIClient()
        with patch('workspace.login_security.authenticate', return_value=None):
            for index in range(100):
                response = client.post('/api/login/', {'username': f'unknown-{index}', 'password': 'wrong'}, format='json')
                self.assertEqual(response.status_code, 401)
            response = client.post('/api/login/', {'username': 'another', 'password': 'wrong'}, format='json')
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response['Retry-After']), 0)
        with patch('workspace.login_security.timezone.now', return_value=timezone.now() + timedelta(minutes=16)):
            self.assertEqual(client.post('/api/login/', {'username': 'another', 'password': 'wrong'}, format='json').status_code, 401)
        self.assertLess(LoginAttempt.objects.count(), 5)

    def test_success_does_not_reset_address_limit(self):
        root = self.bootstrap()
        from .login_security import login_attempt
        from types import SimpleNamespace
        request = SimpleNamespace(META={'REMOTE_ADDR': '192.0.2.8'})
        with patch('workspace.login_security.authenticate', return_value=root):
            for _ in range(100): self.assertEqual(login_attempt(request, 'root', 'valid'), (root, None))
            self.assertIsNotNone(login_attempt(request, 'root', 'valid')[1])

    @override_settings(DEBUG=False, SECURE_SSL_REDIRECT=True, SESSION_COOKIE_SECURE=True,
                       CSRF_COOKIE_SECURE=True, SECURE_HSTS_SECONDS=3600)
    def test_https_redirect_headers_secure_cookies_and_csrf(self):
        root = self.bootstrap()
        browser = APIClient(enforce_csrf_checks=True)
        self.assertEqual(browser.get('/api/session/').status_code, 301)
        response = browser.get('/api/session/', secure=True)
        self.assertEqual(response['Strict-Transport-Security'], 'max-age=3600')
        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertTrue(response.cookies['csrftoken']['secure'])
        body = {'username': 'root', 'password': 'A-long-random-passphrase-963!8'}
        self.assertEqual(browser.post('/api/login/', body, format='json', secure=True).status_code, 403)
        response = browser.post('/api/login/', body, format='json', secure=True, HTTP_X_CSRFTOKEN=response.json()['csrf'], HTTP_ORIGIN='https://testserver')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies['sessionid']['secure'])
        self.assertTrue(response.cookies['sessionid']['httponly'])

    def test_health_reports_version_only_and_redacts_database_errors(self):
        response = APIClient().get('/healthz/')
        self.assertEqual(response.json(), {'ready': True, 'version': '0.30.0'})
        with patch('workspace.health.connection.cursor', side_effect=RuntimeError('database-password-secret')):
            response = APIClient().get('/healthz/')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('secret', response.content.decode())


class HashAndProxyTests(SimpleTestCase):
    def test_production_hasher_uses_salt_and_can_verify_existing_passwords(self):
        hasher = PBKDF2PasswordHasher()
        first = hasher.encode('Long-example-passphrase-549!', hasher.salt())
        second = hasher.encode('Long-example-passphrase-549!', hasher.salt())
        self.assertNotEqual(first, second)
        self.assertTrue(hasher.verify('Long-example-passphrase-549!', first))
        self.assertFalse(hasher.verify('wrong', first))

    async def test_only_loopback_proxy_can_supply_https_and_client_address(self):
        captured = []
        async def app(scope, receive, send): captured.append(scope)
        wrapped = ProxyHeadersMiddleware(app, trusted_hosts='127.0.0.1,::1')
        for address, expected in [('127.0.0.1', 'https'), ('192.0.2.5', 'http')]:
            scope = {'type': 'http', 'scheme': 'http', 'client': (address, 1234),
                     'headers': [(b'x-forwarded-proto', b'https'), (b'x-forwarded-for', b'203.0.113.5')]}
            await wrapped(scope, None, None)
            self.assertEqual(captured[-1]['scheme'], expected)
            self.assertEqual(captured[-1]['client'][0], '203.0.113.5' if address == '127.0.0.1' else address)


class ConcurrentLoginTests(TransactionTestCase):
    def test_simultaneous_failed_signins_cannot_bypass_limit(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from types import SimpleNamespace
        from django.db import connection, connections
        from .login_security import login_attempt
        if connection.vendor != 'postgresql': self.skipTest('Production row-lock test requires PostgreSQL')
        barrier = Barrier(12)
        def attempt(_):
            try:
                barrier.wait(timeout=10)
                return login_attempt(SimpleNamespace(META={'REMOTE_ADDR': '192.0.2.41'}), 'missing', 'wrong')[1]
            finally:
                connections.close_all()
        with patch('workspace.login_security.authenticate', return_value=None), ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(attempt, range(12)))
        self.assertEqual(results.count(None), 8)
        self.assertEqual(sum(value is not None for value in results), 4)
