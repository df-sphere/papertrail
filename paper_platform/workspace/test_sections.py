import copy
import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient
from .archive import Archive, ArchiveError, Conflict, initial_state, immutable_write, fingerprint
from .auth import issue_agent
from .merging import MergeReview, merge_states, validate_state
from .models import Membership
from .tests import RuntimeMixin


class SectionArchiveTests(RuntimeMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.archive = Archive(str(uuid4()))
        self.actor = {'id': 'human:1', 'kind': 'human', 'label': 'Alice', 'deletion_admin': False}
        self.root = {**self.actor, 'id': 'human:root', 'label': 'root', 'deletion_admin': True}
        self.first = self.archive.publish(None, str(uuid4()), self.actor, 'Start paper', {'type': 'create'}, initial_state('Original paper'))

    def change(self, command, branch='master', **kwargs):
        return self.archive.publish(kwargs.get('head', self.archive.head(branch)['id']), kwargs.get('key', str(uuid4())), kwargs.get('actor', self.actor), 'Review change', command, branch=branch)

    def tab(self, title):
        record = self.change({'type': 'tab', 'title': title, 'description': 'Section goal'})
        return next(item for item in record['state']['tabs'].values() if item['title'] == title)['id']

    def fork(self, name, base=None):
        head = self.archive.head()
        return self.archive.fork(name, base or head['id'], 'master', head['id'], self.actor, 'Independent branch', str(uuid4()))

    def test_snapshot_contains_matching_paper_tabs_experiments_and_all_comments(self):
        tab_id = self.tab('Methods')
        data = b'%PDF-1.4\nfirst revision\n%%EOF'
        digest = fingerprint(data)
        immutable_write(self.archive.path / 'artifacts' / digest, data)
        self.change({'type': 'manuscript', 'artifact': {'sha256': digest, 'size': len(data), 'name': 'first.pdf', 'media_type': 'application/pdf'}})
        ex_record = self.change({'type': 'experiment', 'title': 'Control', 'question': 'Does it reproduce?', 'summary': 'First result', 'conclusions': 'Needs more runs', 'tab_ids': [tab_id], 'scripts': [{'name': 'run.py', 'content': 'print(1)\n'}]})
        ex_id = next(iter(ex_record['state']['experiments']))
        for target in [{'kind': 'paper', 'id': 'paper'}, {'kind': 'tab', 'id': tab_id}, *({'kind': 'tab', 'id': name} for name in ['experiments', 'pending', 'history']), {'kind': 'experiment', 'id': ex_id}]:
            before = self.archive.head()
            current = self.change({'type': 'comment', 'target': target, 'body': 'Please inspect ' + target['id']})
            self.assertEqual(current['parent'], before['id'])
            self.assertNotEqual(current['git_commit'], before['git_commit'])
        original = self.archive.head()
        tab_thread = next(t for t in original['state']['threads'].values() if t['target']['id'] == tab_id)
        self.change({'type': 'comment', 'thread_id': tab_thread['id'], 'body': 'Later answer'})
        self.change({'type': 'resolve', 'id': tab_thread['id'], 'resolved': True})
        self.change({'type': 'tab', 'id': tab_id, 'title': 'Renamed methods', 'description': 'Later description'})
        self.change({'type': 'experiment', 'id': ex_id, 'summary': 'Second result', 'conclusions': 'Reproduced', 'scripts': [{'name': 'run.py', 'content': 'print(2)\n'}]})
        later_data = b'%PDF-1.4\nsecond revision\n%%EOF'
        later_digest = fingerprint(later_data)
        immutable_write(self.archive.path / 'artifacts' / later_digest, later_data)
        self.change({'type': 'manuscript', 'artifact': {'sha256': later_digest, 'size': len(later_data), 'name': 'second.pdf', 'media_type': 'application/pdf'}})
        restored = self.fork('restored', original['id'])
        self.assertEqual(restored['state'], original['state'])
        self.assertEqual(restored['state']['manuscript']['sha256'], digest)
        self.assertEqual(restored['state']['tabs'][tab_id]['title'], 'Methods')
        self.assertEqual(len(restored['state']['threads'][tab_thread['id']]['comments']), 1)
        self.assertFalse(restored['state']['threads'][tab_thread['id']]['resolved'])
        self.assertEqual(restored['state']['experiments'][ex_id]['scripts'][0]['content'], 'print(1)\n')
        repo = self.archive.private / f'{self.archive.paper_id}.git'
        git_state = json.loads(subprocess.check_output(['git', '--git-dir', str(repo), 'show', original['git_commit'] + ':workspace.json']))
        self.assertEqual(git_state, original['state'])
        bundle = self.archive.export()
        shutil.rmtree(repo)
        self.archive.rebuild_git()
        self.assertEqual(self.archive.export(), bundle)
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name) / 'restored', PRIVATE_ROOT=Path(self.temp.name) / 'restored-private'):
            Archive.restore_bundle(bundle)
            self.assertEqual(Archive(self.archive.paper_id).export(), bundle)

    def test_tab_order_and_links_are_versioned_without_duplicating_experiments(self):
        a, b = self.tab('Methods'), self.tab('Results')
        record = self.change({'type': 'experiment', 'title': 'Shared evidence', 'question': 'Why?', 'tab_ids': [a, b]})
        ex_id = next(iter(record['state']['experiments']))
        reordered = self.change({'type': 'tab_order', 'ids': [b, a]})
        self.assertEqual(reordered['state']['tabs'][b]['position'], 0)
        self.assertEqual(record['state']['tabs'][a]['position'], 0)
        updated = self.change({'type': 'experiment', 'id': ex_id, 'tab_ids': [b]})
        self.assertEqual(len(updated['state']['experiments']), 1)
        self.assertEqual(updated['state']['experiments'][ex_id]['number'], 1)
        self.assertEqual(record['state']['experiments'][ex_id]['tab_ids'], [a, b])

    def test_invalid_changes_leave_history_unchanged(self):
        a = self.tab('Methods')
        commands = [
            {'type': 'tab', 'title': ''}, {'type': 'tab', 'id': str(uuid4()), 'title': 'Absent'},
            {'type': 'tab', 'title': 'x' * 81}, {'type': 'tab_order', 'ids': []},
            {'type': 'tab_order', 'ids': [a, a]}, {'type': 'tab_order', 'ids': [{}]},
            {'type': 'comment', 'target': {'kind': 'tab', 'id': str(uuid4())}, 'body': 'Bad target'},
            {'type': 'experiment', 'id': {}, 'title': 'Empty id', 'question': 'Invalid'},
        ]
        # A nonempty malformed identifier must fail through normal validation.
        commands[-1]['id'] = {'bad': 'id'}
        for fields in [
            {'tab_ids': [str(uuid4())]}, {'tab_ids': [a, a]}, {'tab_ids': [{}]},
            {'summary': 7}, {'conclusions': 'x' * 10001},
            {'scripts': [{'name': '../secret', 'content': 'bad'}]},
            {'scripts': [{'name': 'run.py', 'content': ''}]},
            {'scripts': [{'name': 'run.py', 'content': 'a'}, {'name': 'run.py', 'content': 'b'}]},
            {'scripts': [{'name': 'run.py', 'content': 'é' * 100000}, {'name': 'more.py', 'content': 'x'}]},
            {'metrics': [{'name': 'x', 'value': True}]},
        ]:
            commands.append({'type': 'experiment', 'title': 'Invalid experiment', 'question': 'Validate', **fields})
        before = self.archive.export()
        for command in commands:
            with self.subTest(command_type=command['type']):
                with self.assertRaises(ArchiveError):
                    self.change(command)
                self.assertEqual(self.archive.export(), before)

    def test_stale_writes_retry_and_branch_isolation(self):
        self.fork('other')
        a = self.tab('Only master')
        before = self.archive.head('other')
        with self.assertRaises(ArchiveError):
            self.change({'type': 'comment', 'target': {'kind': 'tab', 'id': a}, 'body': 'Unavailable here'}, branch='other')
        self.assertEqual(self.archive.head('other'), before)
        head = self.archive.head()['id']
        command = {'type': 'comment', 'target': {'kind': 'tab', 'id': a}, 'body': 'Once'}
        key = str(uuid4())
        first = self.change(command, key=key, head=head)
        self.assertEqual(self.change(command, key=key, head=head), first)
        self.change({'type': 'metadata', 'title': 'Changed content'})
        with self.assertRaises(Conflict):
            self.change({**command, 'body': 'Stale'}, head=head)
        self.assertEqual(len(self.archive.head()['state']['threads']), 1)

    def test_experiment_numbers_remain_unique_across_branches(self):
        self.fork('other')
        first = self.change({'type': 'experiment', 'title': 'First', 'question': 'One'})
        second = self.change({'type': 'experiment', 'title': 'Second', 'question': 'Two'}, branch='other')
        a = next(iter(first['state']['experiments'].values()))
        b = next(iter(second['state']['experiments'].values()))
        self.assertEqual([a['number'], b['number']], [1, 2])
        updated = self.change({'type': 'experiment', 'id': a['id'], 'summary': 'Updated'})
        self.assertEqual(updated['state']['experiments'][a['id']]['number'], 1)

    def test_legacy_snapshots_are_not_rewritten(self):
        archive = Archive(str(uuid4()))
        legacy_state = initial_state('Legacy'); legacy_state.pop('tabs')
        first = archive.publish(None, str(uuid4()), self.actor, 'Legacy content', {'type': 'create'}, legacy_state)
        old_bytes = next((archive.path / 'commits').glob('*.json')).read_bytes()
        archive.publish(first['id'], str(uuid4()), self.actor, 'Add section', {'type': 'tab', 'title': 'New section'})
        self.assertNotIn('tabs', archive.records()[0]['state'])
        self.assertEqual(next((archive.path / 'commits').glob('000000000001-*.json')).read_bytes(), old_bytes)
        shutil.rmtree(archive.private / f'{archive.paper_id}.git')
        archive.rebuild_git()
        self.assertEqual(archive.records()[0]['git_commit'], first['git_commit'])

    def test_merge_retains_tab_edits_experiment_evidence_and_both_replies(self):
        a = self.tab('Methods')
        r = self.change({'type': 'experiment', 'title': 'Control', 'question': 'Why?', 'tab_ids': [a]})
        ex_id = next(iter(r['state']['experiments']))
        r = self.change({'type': 'comment', 'target': {'kind': 'tab', 'id': a}, 'body': 'Question'})
        thread = next(iter(r['state']['threads']))
        self.fork('review')
        self.change({'type': 'tab', 'id': a, 'title': 'Updated methods'})
        self.change({'type': 'experiment', 'id': ex_id, 'summary': 'Measured result'})
        self.change({'type': 'comment', 'thread_id': thread, 'body': 'Target answer'})
        self.change({'type': 'tab', 'id': a, 'title': 'Methods', 'description': 'Reviewed methods'}, branch='review')
        self.change({'type': 'experiment', 'id': ex_id, 'conclusions': 'Limited conclusion'}, branch='review')
        self.change({'type': 'comment', 'thread_id': thread, 'body': 'Source answer'}, branch='review')
        reviews = MergeReview(self.archive)
        p = reviews.create('review', 'master', self.archive.head('review')['id'], self.archive.head()['id'], self.actor, 'Review both', str(uuid4()))
        detail = reviews.detail(p['proposal']['id'])
        self.assertEqual(detail['unresolved'], 0)
        merged = reviews.complete(detail['id'], detail['review_head'], detail['source_head'], detail['target_head'], True, self.root, 'Merge reviewed evidence', str(uuid4()))
        state = merged['state']
        self.assertEqual(state['tabs'][a]['title'], 'Updated methods')
        self.assertEqual(state['tabs'][a]['description'], 'Reviewed methods')
        self.assertEqual(state['experiments'][ex_id]['summary'], 'Measured result')
        self.assertEqual(state['experiments'][ex_id]['conclusions'], 'Limited conclusion')
        self.assertEqual([c['body'] for c in state['threads'][thread]['comments']], ['Question', 'Target answer', 'Source answer'])

    def test_conflicting_tab_and_script_edits_require_review(self):
        a = self.tab('Methods')
        r = self.change({'type': 'experiment', 'title': 'Control', 'question': 'Why?', 'scripts': [{'name': 'run.py', 'content': 'print(1)'}]})
        ex_id = next(iter(r['state']['experiments']))
        base = r['state']; left = copy.deepcopy(base); right = copy.deepcopy(base)
        left['tabs'][a]['title'] = 'Left'; right['tabs'][a]['title'] = 'Right'
        left['experiments'][ex_id]['scripts'][0]['content'] = 'print(2)'
        right['experiments'][ex_id]['scripts'][0]['content'] = 'print(3)'
        _, conflicts = merge_states(base, left, right)
        self.assertCountEqual([c['path'] for c in conflicts], [['tabs', a, 'title'], ['experiments', ex_id, 'scripts']])
        right['experiments'][ex_id]['tab_ids'] = [str(uuid4())]
        with self.assertRaises(ArchiveError):
            validate_state(right)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SectionAPITests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        user = get_user_model()
        self.alice = user.objects.create_user('alice', password='test-password')
        self.reviewer = user.objects.create_user('reviewer', password='test-password')
        self.client = APIClient(); self.client.force_login(self.alice)
        self.pid = str(uuid4())
        response = self.client.post('/api/papers/', {'id': self.pid, 'title': 'Section paper'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 201)
        first = response.json()
        self.client.post(f'/api/papers/{self.pid}/branches/', {'name': 'draft', 'from_branch': 'master', 'base_commit': first['id'], 'expected_head': first['id'], 'note': 'Review'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        Membership.objects.create(paper_id=self.pid, user=self.reviewer, role='reviewer')
        _, token = issue_agent(self.alice, 'SectionAgent', [self.pid])
        self.agent = APIClient(); self.agent.credentials(HTTP_AUTHORIZATION='Bearer ' + token)

    def post(self, command, client=None, branch='draft'):
        return (client or self.client).post(f'/api/papers/{self.pid}/changes/', {'branch': branch, 'expected_head': Archive(self.pid).head(branch)['id'], 'note': 'Review section', 'command': command}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))

    def test_agent_and_human_comments_are_commits_in_the_same_snapshot(self):
        r = self.post({'type': 'tab', 'title': 'Methods'})
        self.assertEqual(r.status_code, 200, r.content)
        tab_id = next(iter(r.json()['state']['tabs']))
        first = self.post({'type': 'comment', 'target': {'kind': 'tab', 'id': tab_id}, 'body': 'Human request'}).json()
        thread = next(iter(first['state']['threads']))
        reply = self.post({'type': 'comment', 'thread_id': thread, 'body': 'Agent response'}, self.agent)
        self.assertEqual(reply.status_code, 200)
        current = reply.json()
        self.assertEqual(current['parent'], first['id'])
        self.assertEqual(current['state']['threads'][thread]['comments'][-1]['actor']['kind'], 'agent')
        old = self.client.get(f'/api/papers/{self.pid}/?branch=draft&commit={first["id"]}').json()
        self.assertEqual(old['state'], first['state'])
        self.assertEqual(len(old['state']['threads'][thread]['comments']), 1)
        compared = self.client.get(f'/api/papers/{self.pid}/compare/?from={first["id"]}&to={current["id"]}')
        self.assertEqual(compared.status_code, 200)
        self.assertIn('Agent response', compared.content.decode())

    def test_reviewers_can_discuss_but_cannot_change_tabs_or_experiments(self):
        tab_id = next(iter(self.post({'type': 'tab', 'title': 'Methods'}).json()['state']['tabs']))
        client = APIClient(); client.force_login(self.reviewer)
        for command in [{'type': 'tab', 'title': 'Unauthorized'}, {'type': 'tab_order', 'ids': [tab_id]}, {'type': 'experiment', 'title': 'Unauthorized', 'question': 'No'}]:
            self.assertEqual(self.post(command, client).status_code, 403)
        comment = self.post({'type': 'comment', 'target': {'kind': 'tab', 'id': tab_id}, 'body': 'Review this'}, client)
        self.assertEqual(comment.status_code, 200)
        thread_id = next(iter(comment.json()['state']['threads']))
        self.assertEqual(self.post({'type': 'resolve', 'id': thread_id, 'resolved': True}, client).status_code, 200)

    def test_master_and_cross_paper_protection_covers_new_commands(self):
        for client in [self.client, self.agent]:
            for command in [{'type': 'tab', 'title': 'No'}, {'type': 'tab_order', 'ids': []}, {'type': 'comment', 'target': {'kind': 'tab', 'id': 'history'}, 'body': 'No'}]:
                self.assertEqual(self.post(command, client, branch='master').status_code, 403)
        foreign = str(uuid4())
        denied = self.agent.post(f'/api/papers/{foreign}/changes/', {'command': {'type': 'tab', 'title': 'No'}, 'note': 'No', 'branch': 'draft'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(denied.status_code, 404)
