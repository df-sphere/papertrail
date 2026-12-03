from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from uuid import uuid4

from .archive import Archive
from .auth import issue_agent
from .models import UserPreferences
from .preferences import FIELDS
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PreferenceTests(RuntimeMixin, TestCase):
    url_preferences = '/api/account/preferences/'

    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.alice = User.objects.create_user('alice', password='test-password-823')
        self.bob = User.objects.create_user('bob', password='test-password-823')
        self.root = User.objects.create_superuser('root', password='test-password-823')
        self.client = APIClient(); self.client.force_login(self.alice)
        self.reviewer = APIClient(); self.reviewer.force_login(self.bob)
        self.root_client = APIClient(); self.root_client.force_login(self.root)
        self.pid = str(uuid4())
        self.seed_paper(self.alice, self.pid, 'Preference test')
        self.archive = Archive(self.pid)

    def test_defaults_are_private_and_do_not_create_rows_or_commits(self):
        before = self.archive.export()
        response = self.client.get(self.url_preferences)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {key: default for key, (_, default) in FIELDS.items()})
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(UserPreferences.objects.exists())
        self.assertEqual(self.archive.export(), before)

    def test_all_preferences_survive_new_session_without_changing_workspace(self):
        before = self.archive.export()
        choices = {key: 137 if key == 'pdfZoom' else not default for key, (_, default) in FIELDS.items()}
        response = self.client.patch(self.url_preferences, choices, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        another_browser = APIClient()
        another_browser.force_login(self.alice)
        self.assertEqual(another_browser.get(self.url_preferences).json(), choices)
        self.assertEqual(self.archive.export(), before)

    def test_partial_updates_keep_other_choices_and_comments_are_independent(self):
        self.client.patch(self.url_preferences, {'showPaperComments': False, 'darkMode': True}, format='json')
        other = APIClient(); other.force_login(self.alice)
        response = other.patch(self.url_preferences, {'showExperimentComments': True}, format='json')
        self.assertFalse(response.json()['showPaperComments'])
        self.assertTrue(response.json()['showExperimentComments'])
        self.assertTrue(response.json()['darkMode'])
        response = self.client.patch(self.url_preferences, {'darkMode': False}, format='json')
        self.assertFalse(response.json()['darkMode'])
        self.assertTrue(response.json()['showExperimentComments'])

    def test_import_only_initializes_missing_values_even_after_retries(self):
        self.client.patch(self.url_preferences, {'darkMode': False}, format='json')
        response = self.client.post(self.url_preferences, {'darkMode': True, 'autoCompile': True}, format='json')
        self.assertFalse(response.json()['darkMode'])
        self.assertTrue(response.json()['autoCompile'])
        self.client.patch(self.url_preferences, {'autoCompile': False}, format='json')
        response = self.client.post(self.url_preferences, {'darkMode': True, 'autoCompile': True}, format='json')
        self.assertFalse(response.json()['darkMode'])
        self.assertFalse(response.json()['autoCompile'])
        self.assertTrue(response.json()['showPaperComments'])

    def test_user_isolation_and_stable_identity_after_username_change(self):
        self.client.patch(self.url_preferences, {'darkMode': True}, format='json')
        self.assertFalse(self.reviewer.get(self.url_preferences).json()['darkMode'])
        self.assertFalse(self.root_client.get(self.url_preferences).json()['darkMode'])
        self.alice.username = 'renamed'; self.alice.save()
        self.assertTrue(self.client.get(self.url_preferences).json()['darkMode'])
        user = get_user_model().objects.create_user('alice', password='replacement-password')
        replacement = APIClient(); replacement.force_login(user)
        self.assertFalse(replacement.get(self.url_preferences).json()['darkMode'])

    def test_rejects_unknown_fields_nonbooleans_and_identity_injection_atomically(self):
        for method in ('patch', 'post'):
            for bad in ({}, [], {'darkMode': 1}, {'darkMode': 'true'}, {'darkMode': None},
                        {'darkMode': True, 'user': self.bob.pk}, {'alwaysShowComments': True}):
                response = getattr(self.client, method)(self.url_preferences, bad, format='json')
                self.assertEqual(response.status_code, 400, (method, bad, response.content))
        self.assertFalse(UserPreferences.objects.exists())

    def test_anonymous_and_agents_cannot_read_or_change_human_preferences(self):
        _, token = issue_agent(self.alice, 'Reader', [self.pid])
        agent = APIClient(); agent.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        for client in (APIClient(), agent):
            for method in ('get', 'patch', 'post'):
                response = getattr(client, method)(self.url_preferences, {'darkMode': True}, format='json')
                self.assertIn(response.status_code, (401, 403))
        self.assertFalse(UserPreferences.objects.exists())

    def test_session_writes_require_csrf(self):
        browser = APIClient(enforce_csrf_checks=True); browser.force_login(self.alice)
        for method in ('patch', 'post'):
            response = getattr(browser, method)(self.url_preferences, {'darkMode': True}, format='json')
            self.assertEqual(response.status_code, 403)
        csrf = browser.get('/api/session/').json()['csrf']
        response = browser.patch(self.url_preferences, {'darkMode': True}, format='json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200)

    def test_zoom_validation_is_atomic_and_independent_of_other_preferences(self):
        before = self.archive.export()
        for bad in (True, False, 0, 24, 301, 100.5, '125', None):
            response = self.client.patch(self.url_preferences, {'pdfZoom': bad, 'darkMode': True}, format='json')
            self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(UserPreferences.objects.exists())
        for zoom in (25, 137, 300):
            response = self.client.patch(self.url_preferences, {'pdfZoom': zoom}, format='json')
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()['pdfZoom'], zoom)
        self.client.patch(self.url_preferences, {'darkMode': True}, format='json')
        self.assertEqual(self.client.get(self.url_preferences).json()['pdfZoom'], 300)
        self.assertEqual(self.reviewer.get(self.url_preferences).json()['pdfZoom'], 100)
        self.assertEqual(self.archive.export(), before)
