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

    def test_root_user_directory_lists_all_active_accounts_without_private_fields(self):
        users = get_user_model()
        users.objects.create_user('disabled', is_active=False)
        users.objects.create_user('unassigned', first_name='New', last_name='Researcher', email='private@example.invalid')
        from .archive import Archive
        before = Archive(self.pid).export()
        response = self.root_client.get('/api/users/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        rows = response.json()
        self.assertEqual([r['username'] for r in rows], ['alice', 'bob', 'root', 'unassigned'])
        self.assertTrue(all(set(row) == {'id', 'username', 'name'} for row in rows))
        self.assertEqual(rows[-1]['name'], 'New Researcher')
        self.assertFalse(Membership.objects.filter(user__username='unassigned').exists())
        self.assertEqual(Archive(self.pid).export(), before)

    def test_user_directory_requires_root_and_delegated_collaborator_permission(self):
        admin = get_user_model().objects.create_superuser('admin')
        admin_client = APIClient(); admin_client.force_login(admin)
        agent, token = issue_agent(self.root, 'RootHelper', [self.pid])
        bot = self.credential_client(token)
        for client in (self.alice_client, self.bob_client, admin_client, bot):
            self.assertEqual(client.get('/api/users/').status_code, 403)
        self.assertEqual(APIClient().get('/api/users/').status_code, 401)
        agent.permissions = {'collaborators': 'allowed'}; agent.save()
        self.assertEqual(bot.get('/api/users/').status_code, 200)
        agent.owner = self.alice; agent.save()
        self.assertEqual(bot.get('/api/users/').status_code, 403)

    def test_membership_response_updates_menu_roles_and_access_without_content_commits(self):
        from .archive import Archive
        new_user = get_user_model().objects.create_user('new-member')
        newcomer = APIClient(); newcomer.force_login(new_user)
        path = f'/api/papers/{self.pid}/'
        before = Archive(self.pid).export()
        self.assertEqual(newcomer.get(path).status_code, 404)
        for role in ('editor', 'editor', 'reviewer'):
            response = self.root_client.post(path+'members/', {'username':'new-member','role':role}, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual([r for r in response.json() if r['user__username']=='new-member'], [{'user__username':'new-member','role':role}])
            self.assertEqual(Membership.objects.filter(paper_id=self.pid,user=new_user).count(), 1)
            self.assertEqual(newcomer.get(path).status_code, 200)
            self.assertEqual(newcomer.get('/api/papers/').json()[0]['id'], self.pid)
        self.assertEqual(self.root_client.get(path+'members/').json(), response.json())
        self.assertEqual(Archive(self.pid).export(), before)

    def test_invalid_collaborator_changes_preserve_membership(self):
        get_user_model().objects.create_user('disabled', is_active=False)
        before = list(Membership.objects.order_by('pk').values())
        path = f'/api/papers/{self.pid}/members/'
        for username, role in [('missing','editor'), ('disabled','editor'), ('root','reviewer'), ('alice','owner')]:
            response = self.root_client.post(path, {'username':username,'role':role}, format='json')
            self.assertEqual(response.status_code, 400)
        self.assertEqual(list(Membership.objects.order_by('pk').values()), before)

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
        self.assertEqual(client.post(f'/api/users/{self.alice.pk}/remove/', {'confirmed': True}, format='json').status_code, 403)
        self.assertEqual(client.post(f'/api/papers/{self.pid}/members/remove/', {'username': 'alice', 'confirmed': True}, format='json').status_code, 403)

    def send(self, client, suffix, body, expected=200):
        response = client.post(f'/api/papers/{self.pid}/{suffix}', body, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, expected, response.content)
        return response.json()

    def branch(self, client, name):
        from .archive import Archive
        head = Archive(self.pid).head()['id']
        return self.send(client, 'branches/', {'name': name, 'base_commit': head, 'expected_head': head, 'note': 'Role fixture'}, 201)

    def change(self, client, branch, command, expected=200):
        from .archive import Archive
        return self.send(client, 'changes/', {'branch': branch, 'expected_head': Archive(self.pid).head(branch)['id'], 'note': 'Role test', 'command': command}, expected)

    def test_creating_another_user_never_changes_authenticated_profile(self):
        self.root.first_name = 'Workspace administrator'; self.root.save()
        before = self.root_client.get('/api/session/').json()['user']
        self.assertEqual(before['name'], 'Workspace administrator')
        self.assertEqual(before['username'], 'root')
        response = self.root_client.post('/api/users/', {'username': 'diego', 'name': 'Diego', 'password': 'new-user-password-234'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.root_client.get('/api/session/').json()['user'], before)
        self.assertEqual(get_user_model().objects.get(username='diego').get_full_name(), 'Diego')
        self.assertEqual(self.alice_client.get('/api/session/').json()['user']['name'], '')

    def test_remove_one_paper_access_preserves_account_other_paper_and_history(self):
        from .archive import Archive
        from .discussions import export
        other = str(uuid4()); self.seed_paper(self.root, other, 'Other paper')
        Membership.objects.create(paper_id=other, user=self.alice, role='editor')
        agent, token = issue_agent(self.alice, 'Both papers', [self.pid, other])
        bot = self.credential_client(token)
        self.change(self.alice_client, 'master', {'type': 'comment', 'body': 'Keep this contribution'})
        before = Archive(self.pid).export(); comments = export(Archive(self.pid))
        result = self.send(self.root_client, 'members/remove/', {'username': 'alice', 'confirmed': True})
        self.assertNotIn('alice', [row['user__username'] for row in result])
        for client in (self.alice_client, bot):
            self.assertEqual(client.get(f'/api/papers/{self.pid}/').status_code, 404)
            self.assertEqual(client.get(f'/api/papers/{other}/').status_code, 200)
        self.alice.refresh_from_db(); agent.refresh_from_db()
        self.assertTrue(self.alice.is_active); self.assertTrue(agent.active)
        self.assertEqual(Archive(self.pid).export(), before)
        self.assertEqual(export(Archive(self.pid)), comments)
        people = self.root_client.get(f'/api/papers/{self.pid}/participants/').json()
        self.assertNotIn(f'human:{self.alice.pk}', [row.get('id') for row in people])
        self.assertNotIn(f'agent:{agent.pk}', [row.get('id') for row in people])
        self.assertEqual(self.send(self.root_client, 'members/remove/', {'username': 'alice', 'confirmed': True}), result)

    def test_remove_user_invalidates_sessions_agents_and_memberships_preserves_records(self):
        from .archive import Archive
        from .discussions import export
        other = str(uuid4()); self.seed_paper(self.root, other, 'Other paper')
        Membership.objects.create(paper_id=other, user=self.alice, role='editor')
        agent, token = issue_agent(self.alice, 'Keep attribution', [self.pid, other], never_expires=True)
        old, _ = issue_agent(self.alice, 'Previously revoked', [self.pid])
        old.active = False; old.revoked_at = timezone.now()-timedelta(days=2); old.save()
        revoked_at = old.revoked_at
        self.change(self.alice_client, 'master', {'type': 'comment', 'body': 'Retain author'})
        before = Archive(self.pid).export(); comments = export(Archive(self.pid))
        path = f'/api/users/{self.alice.pk}/remove/'
        response = self.root_client.post(path, {'confirmed': True}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.alice.refresh_from_db(); agent.refresh_from_db(); old.refresh_from_db()
        self.assertFalse(self.alice.is_active); self.assertFalse(agent.active)
        self.assertIsNotNone(agent.revoked_at); self.assertEqual(old.revoked_at, revoked_at)
        self.assertFalse(Membership.objects.filter(user=self.alice).exists())
        self.assertEqual(self.alice_client.get('/api/papers/').status_code, 401)
        self.assertEqual(self.credential_client(token).get('/api/papers/').status_code, 401)
        self.assertEqual(APIClient().post('/api/login/', {'username': 'alice', 'password': 'alice-password-834'}, format='json').status_code, 401)
        self.assertNotIn('alice', [r['username'] for r in self.root_client.get('/api/users/').json()])
        self.assertEqual(Archive(self.pid).export(), before)
        self.assertEqual(export(Archive(self.pid)), comments)
        self.assertEqual(self.root_client.post(path, {'confirmed': True}, format='json').status_code, 200)
        agent.refresh_from_db(); self.assertIsNotNone(agent.revoked_at)

    def test_removal_requires_root_explicit_confirmation_and_correct_delegation(self):
        admin = get_user_model().objects.create_superuser('other-admin')
        admin_client = APIClient(); admin_client.force_login(admin)
        agent, token = issue_agent(self.root, 'Administrator helper', [self.pid])
        bot = self.credential_client(token)
        account_path = f'/api/users/{self.alice.pk}/remove/'
        member_path = f'/api/papers/{self.pid}/members/remove/'
        for path, body in ((account_path, {'confirmed': True}), (member_path, {'username': 'alice', 'confirmed': True})):
            for client in (self.alice_client, self.bob_client, admin_client, bot):
                self.assertEqual(client.post(path, body, format='json').status_code, 403)
            for confirmation in (False, 1, 'true', None):
                self.assertEqual(self.root_client.post(path, {**body, 'confirmed': confirmation}, format='json').status_code, 400)
            self.assertEqual(self.root_client.post(path, {**body, 'extra': True}, format='json').status_code, 400)
        agent.permissions = {'collaborators': 'allowed'}; agent.save()
        self.assertEqual(bot.post(account_path, {'confirmed': True}, format='json').status_code, 403)
        self.assertEqual(bot.post(member_path, {'username': 'alice', 'confirmed': True}, format='json').status_code, 200)
        agent.permissions = {'users': 'allowed'}; agent.save()
        self.assertEqual(bot.post(account_path, {'confirmed': True}, format='json').status_code, 200)

    def test_root_and_last_active_owner_cannot_be_removed(self):
        before = list(Membership.objects.order_by('pk').values())
        self.assertEqual(self.root_client.post(f'/api/users/{self.root.pk}/remove/', {'confirmed': True}, format='json').status_code, 400)
        self.send(self.root_client, 'members/remove/', {'username': 'root', 'confirmed': True}, 400)
        self.assertEqual(list(Membership.objects.order_by('pk').values()), before)
        other = str(uuid4()); self.seed_paper(self.alice, other, 'Sole owner fixture')
        response = self.root_client.post(f'/api/users/{self.alice.pk}/remove/', {'confirmed': True}, format='json')
        self.assertEqual(response.status_code, 400, response.content)
        self.alice.refresh_from_db(); self.assertTrue(self.alice.is_active)
        self.assertEqual(Membership.objects.filter(user=self.alice).count(), 2)

    def test_editor_and_agent_can_edit_owned_branch_but_not_master_or_another_owners_branch(self):
        from .archive import Archive
        agent, token = issue_agent(self.alice, 'Editor', [self.pid])
        agent.permissions = {'publish': 'allowed'}; agent.save()
        bot = self.credential_client(token)
        self.branch(self.alice_client, 'alice-work'); self.branch(self.root_client, 'root-work')
        for client in (self.alice_client, bot):
            self.change(client, 'alice-work', {'type': 'metadata', 'title': 'Owned branch update'})
            tab = self.change(client, 'alice-work', {'type': 'tab', 'title': 'Results'})
            self.assertTrue(tab['state']['tabs'])
            self.change(client, 'alice-work', {'type': 'experiment', 'title': 'Experiment', 'question': 'What changed?'})
            self.send(client, 'edit/', {'branch': 'alice-work', 'expected_head': Archive(self.pid).head('alice-work')['id'], 'note': 'Paper update',
                'document': {'format': 'markdown', 'title': 'Edited paper', 'body': 'Updated manuscript text.'}})
            self.change(client, 'master', {'type': 'metadata', 'title': 'Forbidden'}, 403)
            self.change(client, 'root-work', {'type': 'metadata', 'title': 'Forbidden'}, 403)
            self.change(client, 'root-work', {'type': 'comment', 'body': 'Allowed on any branch'})
        self.assertEqual(Archive(self.pid).head()['state']['title'], 'Accounts fixture')

    def test_root_and_explicitly_authorized_root_agent_can_edit_master(self):
        agent, token = issue_agent(self.root, 'Root writer', [self.pid])
        bot = self.credential_client(token)
        self.change(bot, 'master', {'type': 'metadata', 'title': 'Needs review'}, 403)
        agent.permissions = {'publish': 'allowed'}; agent.save()
        for client in (self.root_client, bot):
            self.change(client, 'master', {'type': 'metadata', 'title': 'Approved master edit'})

    def test_reviewers_and_agents_can_read_and_discuss_but_cannot_write_content(self):
        from .archive import Archive
        agent, token = issue_agent(self.bob, 'Reviewer', [self.pid])
        agent.permissions = {'publish': 'allowed'}; agent.save()
        bot = self.credential_client(token)
        self.branch(self.alice_client, 'alice-work')
        before = Archive(self.pid).export()
        for client in (self.bob_client, bot):
            for suffix in ('', 'history/', 'branches/', 'staging/', 'discussions/'):
                self.assertEqual(client.get(f'/api/papers/{self.pid}/{suffix}').status_code, 200)
            self.assertTrue(all(not row['can_edit'] for row in client.get(f'/api/papers/{self.pid}/branches/').json()))
            for branch in ('master', 'alice-work'):
                self.change(client, branch, {'type': 'comment', 'body': 'Review comment'})
                for command in ({'type': 'metadata', 'title': 'Forbidden'}, {'type': 'tab', 'title': 'Forbidden'}, {'type': 'experiment', 'title': 'Forbidden', 'question': 'No'}):
                    self.change(client, branch, command, 403)
            for suffix in ('branches/', 'manuscript/', 'experiments/', 'edit/', 'edit/preview/', 'staging/', 'merges/', 'drafts/'):
                self.send(client, suffix, {}, 403)
            room = self.send(client, 'rooms/', {'title': 'Review room', 'description':'Reviewer discussion'}, 201)
            self.assertTrue(room)
        self.assertEqual(Archive(self.pid).export(), before)

    def test_role_downgrade_blocks_existing_drafts_and_agent_credentials_immediately(self):
        from .archive import Archive
        from .models import EditorDraft
        self.branch(self.alice_client, 'alice-work')
        buffer = EditorDraft.objects.create(paper_id=self.pid, owner=self.alice, branch='alice-work', kind='paper',
            base_commit=Archive(self.pid).head('alice-work')['id'], payload={'document': {'format': 'latex', 'body': 'Unfinished edit'}})
        agent, token = issue_agent(self.alice, 'Writer', [self.pid])
        bot = self.credential_client(token)
        row = self.send(bot, 'staging/', {'title': 'Draft', 'branch': 'alice-work', 'expected_head': Archive(self.pid).head('alice-work')['id']}, 201)
        path = f'staging/{row["id"]}/'
        credential = self.send(bot, path+'credential/', {}, 201)['token']
        scoped = self.credential_client(credential)
        self.send(self.root_client, 'members/', {'username': 'alice', 'role': 'reviewer'})
        response = self.alice_client.patch(f'/api/papers/{self.pid}/drafts/{buffer.pk}/',
            {'expected_revision': 1, 'payload': {}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 403, response.content)
        buffer.refresh_from_db(); self.assertEqual(buffer.revision, 1)
        for client in (self.alice_client, bot, scoped):
            state = client.get(f'/api/papers/{self.pid}/{path}').json()
            self.assertFalse(state['can_edit']); self.assertFalse(state['can_approve'])
            for action in ('save', 'submit', 'publish'):
                self.send(client, path, {'action': action, 'expected_revision': row['revision']}, 403)
            self.send(client, path+'credential/', {}, 403)
        self.send(self.root_client, 'members/remove/', {'username': 'alice', 'confirmed': True})
        self.assertEqual(scoped.get(f'/api/papers/{self.pid}/{path}').status_code, 401)
        self.send(self.root_client, 'members/', {'username': 'alice', 'role': 'editor'})
        self.assertEqual(scoped.get(f'/api/papers/{self.pid}/{path}').status_code, 401)

    def test_removing_access_cancels_only_that_papers_jobs_and_retains_private_history(self):
        from .models import AgentService, AgentApproval, ChatConversation, ChatJob, ChatApproval, ChatMessage
        agent, _ = issue_agent(self.alice, 'Chat helper', [self.pid])
        delegation = AgentApproval.objects.create(agent=agent, owner=self.alice, capability='runs', method='POST', path='/api/fixture/',
            request_hash='fixture', display={}, expires_at=timezone.now()+timedelta(hours=1))
        service = AgentService.objects.create(agent=agent, provider='codex', label='Fixture', machine='test', working_directory='/tmp', instance=uuid4(), last_seen=timezone.now())
        jobs = []
        for index, pid in enumerate((self.pid, str(uuid4()))):
            conversation = ChatConversation.objects.create(paper_id=pid, owner=self.alice, service=service, title='Retained chat', branch='master', creation_hash='fixture')
            job = ChatJob.objects.create(conversation=conversation, status='running', claim=uuid4(), request_hash='fixture', token_hash=str(index)*64)
            approval = ChatApproval.objects.create(job=job, claim=job.claim, runtime_id='permission', payload={}, expires_at=timezone.now()+timedelta(hours=1))
            message = ChatMessage.objects.create(conversation=conversation, job=job, role='user', body='Keep chat', event_id=uuid4())
            jobs.append((job, approval, message))
        service.active_job = jobs[0][0].pk; service.save()
        self.send(self.root_client, 'members/remove/', {'username': 'alice', 'confirmed': True})
        for index, (job, approval, message) in enumerate(jobs):
            job.refresh_from_db(); approval.refresh_from_db(); message.refresh_from_db()
            self.assertEqual(job.status, 'cancelled' if index == 0 else 'running')
            self.assertEqual(approval.status, 'cancelled' if index == 0 else 'pending')
            self.assertEqual(message.body, 'Keep chat')
        jobs[0][0].refresh_from_db(); self.assertIsNone(jobs[0][0].token_hash)
        service.refresh_from_db(); self.assertEqual(service.active_job, jobs[0][0].pk)
        delegation.refresh_from_db(); self.assertEqual(delegation.status, 'pending')
        response = self.root_client.post(f'/api/users/{self.alice.pk}/remove/', {'confirmed': True}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        job, approval, message = jobs[1]
        job.refresh_from_db(); approval.refresh_from_db(); message.refresh_from_db(); delegation.refresh_from_db()
        self.assertEqual(job.status, 'cancelled'); self.assertIsNone(job.token_hash)
        self.assertEqual(approval.status, 'cancelled'); self.assertEqual(delegation.status, 'cancelled')
        self.assertEqual(message.body, 'Keep chat')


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
