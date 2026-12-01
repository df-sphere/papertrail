import json
import subprocess
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import test_evidence as evidence_tests, test_tables as table_tests
from .archive import Conflict
from .auth import issue_agent
from .branch_policy import BranchPermissionDenied, branch_creator, require_compatible_head
from .merging import MergeReview
from .models import Membership
from .discussions import read as read_discussions
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BranchPolicyTests(RuntimeMixin, TestCase):
    prepare_evidence = evidence_tests.EvidenceTests.prepare_evidence
    png = evidence_tests.EvidenceTests.png
    file = evidence_tests.EvidenceTests.file
    publish = evidence_tests.EvidenceTests.publish
    saved_experiment = evidence_tests.EvidenceTests.saved_experiment
    add_table = table_tests.TableCommitTests.add_table

    def setUp(self):
        super().setUp()
        self.prepare_evidence()
        Membership.objects.filter(paper_id=self.pid, user=self.bob).update(role='editor')
        self.agent, token = issue_agent(self.alice, 'Writer', [self.pid])
        # These tests isolate branch ownership after the owner permits commits.
        self.agent.permissions = {'publish': 'allowed'}; self.agent.save()
        self.agent_client = APIClient()
        self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)

    def change(self, command, client=None, expected=None, branch='draft/charts', key=None):
        return (client or self.client).post(self.url+'changes/', {
            'branch': branch, 'expected_head': expected or self.archive.head(branch)['id'],
            'note': 'Ownership regression', 'command': command}, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def fork(self, name, client=None):
        head = self.archive.head('draft/charts')
        response = (client or self.client).post(self.url+'branches/', {
            'name': name, 'from_branch': 'draft/charts', 'base_commit': head['id'],
            'expected_head': head['id'], 'note': 'Independent work'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def edit(self, expected, client=None, key=None, **fields):
        return (client or self.client).post(self.url+'edit/', {
            'branch': 'draft/charts', 'expected_head': expected, 'new_branch': None,
            'document': {'format': 'markdown', 'title': 'Updated manuscript', 'body': 'Revised scientific text.'},
            'description': '', 'note': 'Save manuscript', **fields}, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def test_creator_is_stable_after_other_authors_and_account_rename(self):
        creator = branch_creator(self.archive.records(), 'draft/charts')
        for client in (self.reviewer, self.agent_client, self.root_client):
            result = self.change({'type': 'comment', 'body': 'Shared review'}, client)
            self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(branch_creator(self.archive.records(), 'draft/charts'), creator)
        self.alice.username = 'renamed'; self.alice.save()
        self.assertEqual(self.change({'type': 'metadata', 'title': 'Still owned'}).status_code, 200)
        for client, allowed in ((self.client, True), (self.reviewer, False), (self.root_client, False), (self.agent_client, True)):
            branches = {b['name']: b for b in client.get(self.url+'branches/').json()}
            self.assertEqual(branches['draft/charts']['creator'], creator)
            self.assertEqual(branches['draft/charts']['can_edit'], allowed)
        Membership.objects.filter(paper_id=self.pid, user=self.alice).update(role='reviewer')
        self.assertFalse(next(b for b in self.client.get(self.url+'branches/').json() if b['name']=='draft/charts')['can_edit'])
        self.assertEqual(self.change({'type': 'metadata', 'title': 'Lost editor access'}).status_code, 403)

    def test_fork_belongs_to_its_creator_instead_of_inherited_parent(self):
        for client, name in ((self.reviewer, 'bob'), (self.agent_client, 'agent')):
            fork = self.fork(name, client)
            self.assertEqual(branch_creator(self.archive.records(), name), fork['actor'])
            allowed = self.change({'type': 'metadata', 'title': name}, client, branch=name)
            self.assertEqual(allowed.status_code, 200, allowed.content)
            self.assertEqual(self.change({'type': 'metadata', 'title': 'Original owner'}, branch=name).status_code, 200 if name == 'agent' else 403)
            self.assertEqual(self.change({'type': 'comment', 'body': 'Original owner can review'}, branch=name).status_code, 200)

    def test_every_content_route_rejects_noncreators_without_publishing_files(self):
        self.assertEqual(self.publish().status_code, 200)
        base = self.archive.head('draft/charts')['id']
        experiment = self.saved_experiment(self.archive.head('draft/charts'))
        before = self.archive.export()
        files = {p: p.read_bytes() for p in self.archive.path.rglob('*') if p.is_file()}
        commands = [
            {'type': 'metadata', 'title': 'Forbidden'},
            {'type': 'tab', 'title': 'Forbidden'}, {'type': 'tab_order', 'ids': []},
            {'type': 'tab_remove', 'id': str(uuid4())}, {'type': 'tab_experiments', 'id': str(uuid4()), 'experiment_ids': []},
            {'type': 'experiment', 'title': 'Forbidden', 'question': 'Why?'},
            {'type': 'task', 'title': 'Forbidden'},
            {'type': 'delete', 'kind': 'experiment', 'id': experiment['id'], 'reason': 'Forbidden'},
        ]
        for client in (self.reviewer, self.root_client):
            with self.subTest(client=client):
                for command in commands:
                    self.assertEqual(self.change(command, client).status_code, 403)
                self.assertEqual(self.publish(client=client).status_code, 403)
                with patch('workspace.editing.render_pdf', side_effect=AssertionError('Must reject before compiling')):
                    self.assertEqual(self.edit(base, client).status_code, 403)
                upload = client.post(self.url+'manuscript/', {'branch': 'draft/charts', 'expected_head': base,
                    'note': 'Forbidden upload', 'file': SimpleUploadedFile('paper.pdf', b'%PDF-1.4\nunique\n%%EOF')},
                    format='multipart', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
                self.assertEqual(upload.status_code, 403)
                self.assertEqual(self.archive.export(), before)
                self.assertEqual({p: p.read_bytes() for p in self.archive.path.rglob('*') if p.is_file()}, files)

    def test_owner_save_after_comments_retains_full_snapshot_and_exact_retry(self):
        self.add_table(True)
        self.assertEqual(self.publish().status_code, 200)
        base = self.archive.head('draft/charts')
        first = self.change({'type': 'comment', 'body': 'Human review'}, self.reviewer, expected=base['id']).json()
        second = self.change({'type': 'comment', 'body': 'Agent review'}, self.agent_client, expected=base['id']).json()
        self.assertEqual(self.archive.head('draft/charts')['id'],base['id'])
        key = str(uuid4())
        response = self.edit(base['id'], key=key)
        self.assertEqual(response.status_code, 200, response.content)
        saved = response.json()
        self.assertEqual(saved['parent'], base['id'])
        for field in ('experiments', 'tabs'):
            self.assertEqual(saved['state'][field], base['state'][field])
        self.assertEqual(saved['state']['threads'], {})
        self.assertEqual(len(read_discussions(self.archive,'draft/charts')['threads']), 2)
        for digest, artifact in base['state']['artifacts'].items():
            self.assertEqual(saved['state']['artifacts'][digest], artifact)
        repo = self.archive.private / f'{self.pid}.git'
        actual = json.loads(subprocess.check_output(['git', '--git-dir', str(repo), 'show', saved['git_commit']+':workspace.json']))
        self.assertEqual(actual, saved['state'])
        self.assertEqual(self.client.get(self.url+f'?branch=draft/charts&commit={base["id"]}').json()['state'], base['state'])
        count = len(self.archive.records())
        self.assertEqual(self.edit(base['id'], key=key).json(), saved)
        self.assertEqual(len(self.archive.records()), count)

    def test_experiment_and_metadata_saves_preserve_intervening_comments(self):
        base = self.archive.head('draft/charts')
        comment = self.change({'type': 'comment', 'body': 'Review'}, self.reviewer).json()
        saved = self.publish(expected=base['id'])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json()['parent'], base['id'])
        self.assertEqual(saved.json()['state']['threads'], {})
        self.assertEqual(read_discussions(self.archive,'draft/charts')['threads'], comment['discussion']['threads'])
        base = saved.json()
        comment = self.change({'type': 'comment', 'body': 'Second review'}, self.agent_client).json()
        saved = self.change({'type': 'metadata', 'title': 'New title'}, expected=base['id'])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json()['parent'], base['id'])
        self.assertEqual(saved.json()['state']['threads'], {})
        self.assertEqual(read_discussions(self.archive,'draft/charts')['threads'], comment['discussion']['threads'])

    def test_content_change_then_revert_still_conflicts_and_preserves_draft_base(self):
        base = self.archive.head('draft/charts')
        self.assertEqual(self.change({'type': 'metadata', 'title': 'Changed'}).status_code, 200)
        self.assertEqual(self.change({'type': 'metadata', 'title': base['state']['title']}).status_code, 200)
        before = self.archive.export()
        for response in (self.edit(base['id']), self.publish(expected=base['id'])):
            self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(self.archive.export(), before)
        recovered = self.edit(base['id'], new_branch='recovered')
        self.assertEqual(recovered.status_code, 200, recovered.content)
        self.assertEqual(recovered.json()['parent'], base['id'])

    def test_unrelated_and_fork_bases_cannot_skip_history(self):
        other = self.fork('other')
        base = self.archive.head('draft/charts')
        comment = self.change({'type': 'comment', 'body': 'Review'}).json()
        with self.assertRaises(Conflict):
            require_compatible_head(self.archive.records(), self.archive.head('draft/charts'), other['id'])
        with self.assertRaises(Conflict):
            require_compatible_head(self.archive.records(), base, self.initial['id'])

    def test_discussion_status_requires_current_thread_version_not_content_head(self):
        comment = self.change({'type': 'comment', 'body': 'Review'}, self.reviewer).json()
        base=self.archive.head('draft/charts')
        thread = next(iter(comment['discussion']['threads']))
        reply = self.change({'type': 'comment', 'thread_id': thread, 'body': 'Answer'}, self.agent_client).json()
        command = {'type': 'resolve', 'id': thread, 'resolved': True}
        self.assertEqual(self.change({**command,'expected_version':comment['event']['id']}, self.reviewer).status_code, 409)
        resolved = self.change(command, self.reviewer)
        self.assertEqual(resolved.status_code, 200, resolved.content)
        saved = self.edit(base['id'])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(read_discussions(self.archive,'draft/charts')['threads'], resolved.json()['discussion']['threads'])
        deleted = self.change({'type': 'delete', 'kind': 'comment', 'id': thread, 'reason': 'Remove thread'}, self.root_client)
        self.assertEqual(deleted.status_code, 200, deleted.content)
        self.assertEqual(branch_creator(self.archive.records(), 'draft/charts')['id'], f'human:{self.alice.pk}')

    def test_merge_cannot_bypass_destination_creator(self):
        fork = self.fork('root-work', self.root_client)
        self.assertEqual(self.change({'type': 'metadata', 'title': 'Root proposal'}, self.root_client, branch='root-work').status_code, 200)
        reviews = MergeReview(self.archive)
        source = self.archive.head('root-work'); target = self.archive.head('draft/charts')
        record = reviews.create('root-work', 'draft/charts', source['id'], target['id'], fork['actor'], 'Propose content', str(uuid4()))
        proposal = record['proposal']
        before = self.archive.export()
        with self.assertRaises(BranchPermissionDenied):
            reviews.complete(proposal['id'], record['id'], source['id'], target['id'], True, fork['actor'], 'Approve', str(uuid4()))
        self.assertEqual(self.archive.export(), before)
