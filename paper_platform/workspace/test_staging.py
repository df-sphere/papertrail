import copy
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .archive import Archive, ArchiveError
from .auth import issue_agent
from .models import Membership, StagingProposal, StagingRevision
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class StagingTestBase(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model()
        self.root = users.objects.create_superuser('root')
        self.alice = users.objects.create_user('alice')
        self.bob = users.objects.create_user('bob')
        self.pid = str(uuid4())
        self.first = self.seed_paper(self.root, self.pid, 'Original')
        for user in (self.alice, self.bob):
            Membership.objects.create(paper_id=self.pid, user=user, role='editor')
        self.client = APIClient(); self.client.force_login(self.root)
        self.other = APIClient(); self.other.force_login(self.alice)
        self.agent, token = issue_agent(self.root, 'Writer', [self.pid])
        self.bot = APIClient(); self.bot.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        self.archive = Archive(self.pid)
        self.url = f'/api/papers/{self.pid}/staging/'

    def create(self, client=None, review=True, key=None):
        response = (client or self.bot).post(self.url, {'title': 'Research update', 'branch': 'master',
            'expected_head': self.archive.head()['id'], 'review_first': review}, format='json',
            HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def action(self, row, action, client=None, key=None, **extra):
        return (client or self.bot).post(self.url + row['id'] + '/',
            {'action': action, 'expected_revision': row['revision'], **extra}, format='json',
            HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def saved(self, row, commands):
        response = self.action(row, 'save', commands=commands)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def published(self, row, client=None, **extra):
        return self.action(row, 'publish', client=client or self.client, confirmed=True,
            expected_head=row['target_commit'], note='Approved complete update', **extra)



class StagingTests(StagingTestBase):
    def test_draft_changes_start_empty_and_publish_without_unassigning_existing_experiments(self):
        seed = self.saved(self.create(), [{'type': 'tab', 'title': 'Existing results'}])
        section = next(iter(seed['state']['tabs']))
        seed = self.saved(seed, [
            {'type': 'experiment', 'title': 'Existing linked experiment', 'question': 'Baseline?', 'tab_ids': [section]},
            {'type': 'paper', 'document': {'format': 'markdown', 'title': 'Existing paper', 'body': 'Existing text.'}},
        ])
        self.assertEqual(self.published(self.action(seed, 'submit').json()).status_code, 200)
        baseline = self.archive.head()
        existing_id = next(iter(baseline['state']['experiments']))
        row = self.create()
        self.assertEqual(row['changes'], {'paper': False, 'experiments': {}, 'tabs': {}})
        self.assertEqual(row['diff'], [])
        self.assertEqual(row['state']['experiments'], baseline['state']['experiments'])
        row = self.saved(row, [{'type': 'experiment', 'title': 'New unassigned result', 'question': 'New?'}])
        new_id = next(key for key in row['state']['experiments'] if key != existing_id)
        self.assertEqual(row['changes']['experiments'], {new_id: {'kind': 'added', 'title': 'New unassigned result'}})
        self.assertEqual(self.archive.head()['id'], baseline['id'])
        retained = self.client.get(self.url + row['id'] + '/?revision=1').json()
        self.assertEqual(retained['changes']['experiments'], {})
        self.assertEqual(retained['diff'], [])
        ready = self.action(row, 'submit').json()
        self.assertEqual(self.published(ready).status_code, 200)
        after = self.archive.head()['state']
        self.assertEqual(after['experiments'][existing_id], baseline['state']['experiments'][existing_id])
        self.assertEqual(after['experiments'][existing_id]['tab_ids'], [section])
        self.assertEqual(after['experiments'][new_id]['tab_ids'], [])
        self.assertEqual(after['tabs'], baseline['state']['tabs'])
        self.assertEqual(after['manuscript']['source'], baseline['state']['manuscript']['source'])

    def test_change_summary_tracks_edits_removals_and_restorations(self):
        from .staging import workspace_changes
        before = {'title': 'Paper', 'tabs': {'s': {'title': 'Results'}}, 'experiments': {
            'a': {'title': 'Experiment', 'tab_ids': ['s']},
            'b': {'title': 'Old experiment', 'deleted': {'reason': 'Archived'}},
        }}
        after = copy.deepcopy(before)
        after['tabs']['s']['removed'] = True
        after['experiments']['a']['tab_ids'] = []
        after['experiments']['b'].pop('deleted')
        result = workspace_changes(before, after)
        self.assertFalse(result['paper'])
        self.assertEqual(result['tabs']['s']['kind'], 'removed')
        self.assertEqual(result['experiments']['a']['kind'], 'updated')
        self.assertEqual(result['experiments']['b']['kind'], 'restored')
        after['experiments']['a']['deleted'] = {'reason': 'Archived'}
        self.assertEqual(workspace_changes(before, after)['experiments']['a']['kind'], 'removed')

    def test_refreshed_draft_excludes_unrelated_destination_changes(self):
        row = self.saved(self.create(), [{'type': 'experiment', 'title': 'Draft experiment', 'question': 'Draft?'}])
        response = self.client.post(f'/api/papers/{self.pid}/changes/', {'branch': 'master',
            'expected_head': self.archive.head()['id'], 'note': 'Concurrent branch edit',
            'command': {'type': 'metadata', 'title': 'Independent paper title'}}, format='json',
            HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        refreshed = self.action(row, 'refresh')
        self.assertEqual(refreshed.status_code, 200, refreshed.content)
        value = refreshed.json()
        self.assertFalse(value['changes']['paper'])
        self.assertEqual(value['state']['title'], 'Independent paper title')
        self.assertEqual(len(value['changes']['experiments']), 1)

    def test_reviewed_paper_experiment_and_section_publish_as_one_commit(self):
        row = self.create()
        before = self.archive.export()
        row = self.saved(row, [{'type': 'tab', 'title': 'Results'}])
        section = next(iter(row['state']['tabs']))
        row = self.saved(row, [
            {'type': 'experiment', 'title': 'Comparison', 'question': 'What changed?', 'tab_ids': [section]},
            {'type': 'paper', 'document': {'format': 'markdown', 'title': 'Updated paper', 'body': '## Results\nThe comparison is retained.'}},
        ])
        self.assertEqual(self.archive.export(), before)
        self.assertTrue(any(item['path'] == 'manuscript.md' for item in row['diff']))
        preview = self.bot.post(self.url + row['id'] + '/preview/', {'expected_revision': row['revision']}, format='json')
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertIn('pdf_base64', preview.json())
        ready = self.action(row, 'submit')
        self.assertEqual(ready.status_code, 200, ready.content); row = ready.json()
        self.assertEqual(self.published(row, self.bot).status_code, 403)
        result = self.published(row)
        self.assertEqual(result.status_code, 200, result.content)
        head = self.archive.head()
        self.assertEqual(head['parent'], self.first['id'])
        self.assertEqual(len(self.archive.records()), len(before['records']) + 1)
        self.assertEqual(head['state']['title'], 'Updated paper')
        self.assertEqual(next(iter(head['state']['experiments'].values()))['tab_ids'], [section])
        self.assertEqual(head['staging']['proposed_by']['kind'], 'agent')
        self.assertEqual(result.json()['result_commit'], head['id'])
        self.assertEqual(result.json()['status'], 'published')

    def test_direct_mode_publishes_only_with_current_permission(self):
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        row = self.saved(self.create(review=False), [{'type': 'metadata', 'title': 'Direct update'}])
        self.agent.permissions = {'publish': 'approval'}; self.agent.save()
        self.assertEqual(self.published(row, self.bot).status_code, 403)
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        result = self.published(row, self.bot)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(self.archive.head()['actor']['kind'], 'agent')

    def test_permission_settings_force_review_and_guard_ordinary_write_routes(self):
        url = f'/api/agents/{self.agent.pk}/permissions/'
        self.assertEqual(self.other.patch(url, {'permissions': {'publish': 'approval'}}, format='json').status_code, 404)
        self.assertEqual(self.bot.patch(url, {'permissions': {'publish': 'allowed'}}, format='json').status_code, 403)
        self.assertEqual(self.client.patch(url, {'permissions': {'publish': 'approval'}}, format='json').status_code, 200)
        row = self.create(review=False)
        self.assertTrue(row['review_required'])
        body = {'branch': 'master', 'expected_head': self.first['id'], 'note': 'Bypass',
                'command': {'type': 'metadata', 'title': 'Bypass'}}
        self.assertEqual(self.bot.post(f'/api/papers/{self.pid}/changes/', body, format='json',
            HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code, 403)
        body.update(document={'format': 'markdown', 'title': 'Bypass', 'body': 'Unreviewed'}, new_branch='bypass')
        self.assertEqual(self.bot.post(f'/api/papers/{self.pid}/edit/', body, format='json',
            HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code, 403)
        self.assertEqual(self.archive.head()['id'], self.first['id'])
        self.assertEqual(self.client.patch(url, {'permissions': {'publish': 'anything'}}, format='json').status_code, 400)

    def test_comments_are_shared_revision_anchored_and_do_not_change_draft_or_branch(self):
        row = self.create()
        payload = {'revision': row['revision'], 'body': 'Please include the control.'}
        key = str(uuid4())
        for _ in range(2):
            result = self.other.post(self.url + row['id'] + '/comments/', payload, format='json', HTTP_IDEMPOTENCY_KEY=key)
            self.assertEqual(result.status_code, 200, result.content)
            self.assertEqual(result.json()['revision'], row['revision'])
            self.assertEqual(len(result.json()['comments']), 1)
        self.assertEqual(result.json()['comments'][0]['actor']['username'], 'alice')
        self.assertEqual(self.action(row, 'save', self.other, commands=[{'type': 'metadata', 'title': 'No'}]).status_code, 403)
        self.assertEqual(self.archive.head()['id'], self.first['id'])

    def test_draft_revision_check_preserves_competing_edits_and_idempotency(self):
        row = self.create(); key = str(uuid4())
        commands = [{'type': 'metadata', 'title': 'First saved edit'}]
        first = self.action(row, 'save', key=key, commands=commands)
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(self.action(row, 'save', key=key, commands=commands).json()['revision'], first.json()['revision'])
        self.assertEqual(self.action(row, 'save', commands=[{'type': 'metadata', 'title': 'Stale edit'}]).status_code, 409)
        self.assertEqual(StagingRevision.objects.filter(proposal_id=row['id']).count(), 2)
        self.assertEqual(StagingProposal.objects.get(pk=row['id']).state['title'], 'First saved edit')

    def test_changed_head_requires_refresh_conflict_choices_and_new_review(self):
        row = self.saved(self.create(), [{'type': 'metadata', 'title': 'Proposed'}])
        changed = self.client.post(f'/api/papers/{self.pid}/changes/', {'branch': 'master',
            'expected_head': self.first['id'], 'note': 'Concurrent human edit',
            'command': {'type': 'metadata', 'title': 'Human change'}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.action(row, 'submit').status_code, 409)
        refreshed = self.action(row, 'refresh').json()
        self.assertEqual(refreshed['remaining'], 1)
        self.assertEqual(self.published(refreshed).status_code, 409)
        picked = self.action(refreshed, 'resolve', conflict_id=refreshed['conflicts'][0]['id'], choice='incoming')
        self.assertEqual(picked.status_code, 200, picked.content)
        row = self.action(picked.json(), 'submit').json()
        result = self.published(row)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(self.archive.head()['parent'], changed.json()['id'])
        self.assertEqual(self.archive.head()['state']['title'], 'Proposed')

    def test_bad_compile_stays_saved_and_never_publishes(self):
        row = self.saved(self.create(), [{'type': 'paper', 'document': {'format': 'latex', 'title': 'Broken', 'body': 'broken source'}}])
        with patch('workspace.editing.render_pdf', side_effect=ArchiveError('LaTeX compile failed')):
            self.assertEqual(self.action(row, 'submit').status_code, 400)
        self.assertEqual(self.archive.head()['id'], self.first['id'])
        self.assertEqual(StagingProposal.objects.get(pk=row['id']).state['manuscript']['source']['body'], 'broken source')
        row = self.saved(row, [{'type': 'paper', 'document': {'format': 'markdown', 'title': 'Fixed', 'body': 'Valid source'}}])
        self.assertEqual(self.action(row, 'submit').status_code, 200)

    def test_changes_after_submission_need_fresh_submission_and_approval(self):
        row = self.saved(self.create(), [{'type': 'metadata', 'title': 'First'}])
        row = self.action(row, 'submit').json()
        changed = self.saved(row, [{'type': 'metadata', 'title': 'Second'}])
        self.assertEqual(changed['status'], 'draft')
        self.assertEqual(self.published(row).status_code, 409)
        self.assertEqual(self.published(changed).status_code, 409)

    def test_inbox_and_details_recheck_agent_scope_and_membership(self):
        row = self.create()
        self.assertEqual(len(self.bot.get('/api/staging/').json()['items']), 1)
        self.agent.paper_ids = []; self.agent.save()
        self.assertEqual(self.bot.get('/api/staging/').json()['items'], [])
        self.assertEqual(self.bot.get(self.url + row['id'] + '/').status_code, 404)
        Membership.objects.filter(user=self.alice, paper_id=self.pid).delete()
        self.assertEqual(self.other.get(self.url + row['id'] + '/').status_code, 404)

    def test_inbox_uses_metadata_without_fetching_large_draft_payloads(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        row = self.create()
        with CaptureQueriesContext(connection) as queries:
            response = self.bot.get('/api/staging/')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['items'][0]['id'], row['id'])
        selects = [query['sql'] for query in queries if 'FROM "workspace_stagingproposal"' in query['sql']]
        self.assertEqual(len(selects), 1, selects)
        for field in ('state', 'merge_paper', 'runs', 'resolutions'):
            self.assertNotIn(f'"workspace_stagingproposal"."{field}"', selects[0])

    def test_run_reports_and_unassigned_experiments_survive_review(self):
        row = self.create()
        run = {'id': str(uuid4()), 'status': 'completed', 'title': 'Data loading benchmark',
               'command': 'python benchmark.py', 'job_id': '123', 'summary': 'Completed locally'}
        response = self.action(row, 'run', run=run)
        self.assertEqual(response.status_code, 200, response.content)
        row = self.saved(response.json(), [{'type': 'experiment', 'title': run['title'], 'question': 'How long does input loading take?'}])
        row = self.action(row, 'submit').json()
        result = self.published(row)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()['runs'][0]['job_id'], '123')
        self.assertEqual(next(iter(self.archive.head()['state']['experiments'].values()))['tab_ids'], [])

    def test_successful_publication_is_recovered_after_database_failure(self):
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        row = self.saved(self.create(review=False), [{'type': 'metadata', 'title': 'Retained publication'}])
        key = str(uuid4())
        with patch('workspace.staging.remember', side_effect=RuntimeError('Database interruption')):
            with self.assertRaises(RuntimeError):
                self.published(row, self.bot, key=key)
        head = self.archive.head()['id']
        result = self.published(row, self.bot, key=key)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()['result_commit'], head)
        self.assertEqual(self.archive.head()['id'], head)


class DraftDeletionTests(StagingTestBase):
    def delete(self, row, client=None, identity=None, **extra):
        return (client or self.client).delete(self.url+row['id']+'/',
            {'expected_revision': row['revision'], 'confirmed': True, **extra}, format='json',
            HTTP_IDEMPOTENCY_KEY=identity or str(uuid4()))

    def test_owner_deletes_unpublished_draft_retaining_history_and_branches(self):
        from .models import StagingCredential
        row = self.saved(self.create(), [{'type':'metadata', 'title':'Unpublished title'}])
        token = self.bot.post(self.url+row['id']+'/credential/', {}, format='json')
        self.assertEqual(token.status_code, 201)
        before = self.archive.head()['id']
        identity = str(uuid4())
        deleted = self.delete(row, identity=identity)
        self.assertEqual(deleted.status_code, 204, deleted.content)
        self.assertEqual(self.delete(row, identity=identity).status_code, 204)
        retained = StagingProposal.objects.get(pk=row['id'])
        self.assertEqual(retained.status, 'deleted')
        self.assertEqual(retained.revision, row['revision']+1)
        self.assertEqual(retained.state['title'], 'Unpublished title')
        self.assertEqual(retained.stagingrevision_set.last().action, 'delete')
        self.assertFalse(StagingCredential.objects.filter(proposal=retained).exists())
        self.assertEqual(self.client.get(self.url+row['id']+'/').status_code, 404)
        self.assertEqual(self.client.get(self.url+row['id']+'/?revision=1').status_code, 404)
        self.assertEqual(self.action(row, 'publish', client=self.client).status_code, 404)
        self.assertFalse(any(item['id']==row['id'] for item in self.client.get(self.url).json()))
        self.assertFalse(any(item['id']==row['id'] for item in self.client.get('/api/staging/?closed=1').json()['items']))
        self.assertEqual(self.archive.head()['id'], before)

    def test_delete_requires_human_owner_confirmation_and_current_revision(self):
        row = self.create()
        self.assertEqual(self.delete(row, self.other).status_code, 403)
        self.assertEqual(self.delete(row, self.bot).status_code, 403)
        self.assertEqual(self.delete(row, confirmed=False).status_code, 400)
        self.assertEqual(self.delete(row, expected_revision=row['revision']-1).status_code, 409)
        self.assertNotEqual(StagingProposal.objects.get(pk=row['id']).status, 'deleted')
        closed = self.action(row, 'reject', client=self.client).json()
        self.assertTrue(closed['can_delete'])
        self.assertEqual(self.delete(closed).status_code, 204)

    def test_published_drafts_cannot_be_deleted_or_commits_removed(self):
        row = self.saved(self.create(), [{'type':'metadata','title':'Committed title'}])
        ready = self.action(row, 'submit', client=self.client)
        self.assertEqual(ready.status_code,200,ready.content)
        response = self.published(ready.json())
        self.assertEqual(response.status_code,200,response.content)
        published = response.json()
        self.assertFalse(published['can_delete'])
        before = self.archive.head()['id']
        self.assertEqual(self.delete(published).status_code, 409)
        self.assertEqual(self.archive.head()['id'], before)
        # Covers publication succeeding in Git before database recovery.
        StagingProposal.objects.filter(pk=row['id']).update(status='draft', result_commit='')
        self.assertEqual(self.delete(published).status_code, 409)

    def test_non_root_can_delete_own_draft(self):
        fork = self.other.post(f'/api/papers/{self.pid}/branches/', {'name':'alice/draft',
            'from_branch':'master','base_commit':self.first['id'],'expected_head':self.first['id'],
            'note':'Own draft'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code,201,fork.content)
        created = self.other.post(self.url, {'title':'Alice draft','branch':'alice/draft',
            'expected_head':fork.json()['id']},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(created.status_code,201,created.content)
        self.assertTrue(created.json()['can_delete'])
        self.assertEqual(self.delete(created.json(),self.other).status_code,204)
