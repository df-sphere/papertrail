from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .auth import issue_agent
from .models import Agent, Membership
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AccountControlTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model()
        self.root = users.objects.create_superuser('root', password='root-password-834')
        self.alice = users.objects.create_user('alice', password='alice-password-834')
        self.bob = users.objects.create_user('bob')
        self.pid = str(uuid4())
        self.seed_paper(self.root, self.pid, 'Accounts fixture')
        Membership.objects.create(paper_id=self.pid, user=self.alice, role='editor')
        Membership.objects.create(paper_id=self.pid, user=self.bob, role='reviewer')
        self.root_client = APIClient(); self.root_client.force_login(self.root)
        self.alice_client = APIClient(); self.alice_client.force_login(self.alice)
        self.bob_client = APIClient(); self.bob_client.force_login(self.bob)

    def create_agent(self, client=None, **extra):
        return (client or self.alice_client).post('/api/agents/',
            {'name': 'Writer', 'paper_ids': [self.pid], **extra}, format='json')

    def credential_client(self, token):
        client = APIClient(); client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        return client

    def test_default_expiration_and_nonexpiring_authentication_and_recipients(self):
        now = timezone.now()
        with patch('workspace.auth.timezone.now', return_value=now):
            default = self.create_agent()
            permanent = self.create_agent(never_expires=True, name='Long-lived')
        self.assertEqual(default.status_code, 201, default.content)
        self.assertEqual(permanent.status_code, 201, permanent.content)
        dated = Agent.objects.get(pk=default.json()['id'])
        self.assertEqual(dated.expires_at, now+timedelta(days=30))
        self.assertIsNone(permanent.json()['expires_at'])
        client = self.credential_client(permanent.json()['token'])
        with patch('workspace.auth.timezone.now', return_value=now+timedelta(days=3650)):
            self.assertEqual(client.get('/api/papers/').status_code, 200)
            self.assertEqual(self.credential_client(default.json()['token']).get('/api/papers/').status_code, 401)
            response = client.get(f'/api/papers/{self.pid}/participants/')
            self.assertEqual(response.status_code, 200, response.content)
            recipients = response.json()
        ids = {row.get('id') for row in recipients}
        self.assertIn('agent:'+permanent.json()['id'], ids)
        self.assertNotIn('agent:'+default.json()['id'], ids)
        self.assertEqual(client.post('/api/agents/', {}, format='json').status_code, 403)
        self.alice.is_active = False; self.alice.save()
        self.assertEqual(client.get('/api/papers/').status_code, 401)

    def test_nonexpiring_tokens_keep_scope_membership_and_revocation_guards(self):
        response = self.create_agent(never_expires=True)
        client = self.credential_client(response.json()['token'])
        other = str(uuid4()); self.seed_paper(self.root, other, 'Private')
        self.assertEqual(client.get(f'/api/papers/{other}/').status_code, 404)
        Membership.objects.filter(paper_id=self.pid, user=self.alice).delete()
        self.assertEqual(client.get(f'/api/papers/{self.pid}/').status_code, 404)
        revoke = self.alice_client.post(f'/api/agents/{response.json()["id"]}/revoke/', {}, format='json')
        self.assertEqual(revoke.status_code, 200)
        self.assertEqual(client.get('/api/papers/').status_code, 401)

    def test_invalid_lifetime_or_owner_injection_creates_no_token(self):
        for data in ({'never_expires': 'true'}, {'never_expires': 1}, {'never_expires': None},
                     {'owner_id': self.bob.pk}, {'expires_at': None}):
            response = self.create_agent(**data)
            self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(Agent.objects.exists())

    def test_every_user_can_create_only_owned_agents_and_revoke_only_owned_tokens(self):
        for user, client in ((self.root, self.root_client), (self.alice, self.alice_client), (self.bob, self.bob_client)):
            response = self.create_agent(client, never_expires=True)
            self.assertEqual(response.status_code, 201, response.content)
            agent = Agent.objects.get(pk=response.json()['id'])
            self.assertEqual(agent.owner, user)
            other_client = self.alice_client if user == self.root else self.root_client
            self.assertEqual(other_client.post(f'/api/agents/{agent.pk}/revoke/', {}, format='json').status_code, 404)
            self.assertEqual([str(row['id']) for row in client.get('/api/agents/').json()], [str(agent.pk)])
        self.assertEqual(self.create_agent(paper_ids=[str(uuid4())]).status_code, 404)

    def test_only_latest_three_revocations_are_listed_without_deletion_or_reordering_on_retry(self):
        kept, _ = issue_agent(self.alice, 'Keep active', [self.pid], never_expires=True)
        expired, _ = issue_agent(self.alice, 'Expired, not revoked', [self.pid])
        expired.expires_at = timezone.now()-timedelta(days=1); expired.save()
        legacy, _ = issue_agent(self.alice, 'Legacy revoked', [self.pid])
        legacy.active = False; legacy.save()
        rows, now = [], timezone.now()
        for index in range(5):
            row, _ = issue_agent(self.alice, f'Revoked {index}', [self.pid])
            with patch('workspace.views.timezone.now', return_value=now+timedelta(seconds=index)):
                response = self.alice_client.post(f'/api/agents/{row.pk}/revoke/', {}, format='json')
                self.assertEqual(response.status_code, 200)
            rows.append(row)
        again = self.alice_client.post(f'/api/agents/{rows[0].pk}/revoke/', {}, format='json')
        self.assertEqual(again.status_code, 200)
        rows[0].refresh_from_db(); self.assertEqual(rows[0].revoked_at, now)
        response = self.alice_client.get('/api/agents/')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual([row['id'] for row in response.json() if not row['active']], [str(r.pk) for r in reversed(rows[-3:])])
        self.assertEqual({row['id'] for row in response.json() if row['active']}, {str(kept.pk), str(expired.pk)})
        self.assertEqual(Agent.objects.filter(owner=self.alice).count(), 8)
        for row in response.json():
            self.assertNotIn('token_hash', row)
            self.assertNotIn('token', row)

    def test_password_change_revokes_permanent_tokens_without_rewriting_previous_revocations(self):
        response = self.create_agent(never_expires=True)
        client = self.credential_client(response.json()['token'])
        old, _ = issue_agent(self.alice, 'Already revoked', [self.pid])
        old.active = False; old.revoked_at = timezone.now()-timedelta(days=5); old.save()
        previous = old.revoked_at
        password = {'current_password': 'alice-password-834', 'password': 'fresh-secure-password-947'}
        failed = self.alice_client.patch('/api/account/', {**password, 'name': 123}, format='json')
        self.assertEqual(failed.status_code, 400, failed.content)
        self.assertEqual(client.get('/api/papers/').status_code, 200)
        success = self.alice_client.patch('/api/account/', password, format='json')
        self.assertEqual(success.status_code, 200, success.content)
        self.assertEqual(client.get('/api/papers/').status_code, 401)
        row = Agent.objects.get(pk=response.json()['id'])
        self.assertIsNotNone(row.revoked_at)
        old.refresh_from_db(); self.assertEqual(old.revoked_at, previous)

    def test_listing_stays_consistent_when_another_session_revokes_during_read(self):
        agent, _ = issue_agent(self.alice, 'Concurrent revocation', [self.pid])
        original = QuerySet._fetch_all
        fired = False
        def fetch_then_revoke(query):
            nonlocal fired
            original(query)
            if query.model is Agent and not fired:
                fired = True
                Agent.objects.filter(pk=agent.pk).update(active=False, revoked_at=timezone.now())
        with patch.object(QuerySet, '_fetch_all', fetch_then_revoke):
            response = self.alice_client.get('/api/agents/')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([row['id'] for row in response.json()], [str(agent.pk)])
        self.assertTrue(response.json()[0]['active'])
        self.assertFalse(self.alice_client.get('/api/agents/').json()[0]['active'])

    def test_only_human_root_can_create_users(self):
        admin = get_user_model().objects.create_superuser('admin')
        admin_client = APIClient(); admin_client.force_login(admin)
        _, token = issue_agent(self.root, 'RootAgent', [self.pid], never_expires=True)
        request = {'username': 'new-person', 'name': 'New Person', 'password': 'initial-strong-password-948'}
        for client in (self.alice_client, self.bob_client, admin_client, self.credential_client(token)):
            response = client.post('/api/users/', request, format='json')
            self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(APIClient().post('/api/users/', request, format='json').status_code, 401)
        success = self.root_client.post('/api/users/', request, format='json')
        self.assertEqual(success.status_code, 201, success.content)
        user = get_user_model().objects.get(username='new-person')
        self.assertTrue(user.check_password(request['password']))
        self.assertFalse(user.is_staff); self.assertFalse(user.is_superuser)
        self.assertEqual(user.get_full_name(), 'New Person')
        self.assertFalse(Membership.objects.filter(user=user).exists())
        self.assertNotIn('password', success.content.decode())
        client = APIClient()
        login = client.post('/api/login/', {'username': user.username, 'password': request['password']}, format='json')
        self.assertEqual(login.status_code, 200, login.content)
        membership = self.root_client.post(f'/api/papers/{self.pid}/members/', {'username': user.username, 'role': 'editor'}, format='json')
        self.assertEqual(membership.status_code, 200, membership.content)
        self.assertEqual(self.create_agent(client, never_expires=True).status_code, 201)

    def test_non_root_paper_owners_and_their_agents_cannot_add_collaborators(self):
        Membership.objects.filter(paper_id=self.pid, user=self.alice).update(role='owner')
        agent, token = issue_agent(self.alice, 'Membership helper', [self.pid], never_expires=True)
        agent.permissions = {'collaborators': 'allowed'}
        agent.save(update_fields=['permissions'])
        endpoint = f'/api/papers/{self.pid}/members/'
        body = {'username': self.bob.username, 'role': 'editor'}
        for client in (self.alice_client, self.credential_client(token)):
            response = client.post(endpoint, body, format='json')
            self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(Membership.objects.get(paper_id=self.pid, user=self.bob).role, 'reviewer')
        response = self.root_client.post(endpoint, body, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Membership.objects.get(paper_id=self.pid, user=self.bob).role, 'editor')

    def test_invalid_duplicate_or_privileged_user_requests_leave_accounts_unchanged(self):
        base = {'username': 'new-person', 'name': '', 'password': 'initial-strong-password-948'}
        before = get_user_model().objects.count()
        for data in ({'username': 'alice'}, {'username': 'spaces here'}, {'password': 'short'},
                     {'password': None}, {'is_superuser': True}, {'is_staff': True}, {'name': ['wrong type']},
                     {'paper_ids': [self.pid]}):
            response = self.root_client.post('/api/users/', {**base, **data}, format='json')
            self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(get_user_model().objects.count(), before)
        self.assertEqual(self.root_client.post('/api/users/', base, format='json').status_code, 201)
        self.assertEqual(self.root_client.post('/api/users/', base, format='json').status_code, 400)
        self.assertEqual(get_user_model().objects.count(), before+1)

    def test_new_sensitive_endpoints_still_require_csrf_for_human_sessions(self):
        client = APIClient(enforce_csrf_checks=True); client.force_login(self.root)
        self.assertEqual(client.post('/api/users/', {'username': 'new', 'password': 'initial-strong-password-948'}, format='json').status_code, 403)
        self.assertEqual(self.create_agent(client, never_expires=True).status_code, 403)


class TokenMigrationTests(TransactionTestCase):
    def test_existing_tokens_keep_exact_credentials_dates_and_status(self):
        before = [('workspace', '0008_shared_branch_conflicts')]
        after = [('workspace', '0009_agent_token_controls')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        apps = executor.loader.project_state(before).apps
        user = apps.get_model('auth', 'User').objects.create(username='migration-user')
        old = apps.get_model('workspace', 'Agent')
        for index in range(2):
            old.objects.create(owner_id=user.pk, name=f'Legacy {index}', token_hash=str(index)*64,
                active=index == 0, expires_at=timezone.now()+timedelta(days=index), paper_ids=[str(uuid4())])
        fields = ('id', 'owner_id', 'name', 'token_hash', 'active', 'expires_at', 'paper_ids')
        values = list(old.objects.order_by('id').values(*fields))
        executor = MigrationExecutor(connection); executor.migrate(after)
        migrated = executor.loader.project_state(after).apps.get_model('workspace', 'Agent')
        self.assertEqual(list(migrated.objects.order_by('id').values(*fields)), values)
        self.assertTrue(all(row.revoked_at is None for row in migrated.objects.all()))
