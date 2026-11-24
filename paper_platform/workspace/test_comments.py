import copy
import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from .archive import Archive, ArchiveError
from .auth import issue_agent
from .merging import merge_states, validate_state
from .models import Membership
from . import test_evidence as evidence_tests, test_tables as table_tests
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CommentTests(RuntimeMixin, TestCase):
    prepare_evidence = evidence_tests.EvidenceTests.prepare_evidence
    png = evidence_tests.EvidenceTests.png
    file = evidence_tests.EvidenceTests.file
    publish = evidence_tests.EvidenceTests.publish
    saved_experiment = evidence_tests.EvidenceTests.saved_experiment
    add_table = table_tests.TableCommitTests.add_table

    def setUp(self):
        super().setUp()
        self.prepare_evidence()
        self.alice.first_name = 'Alice Display'; self.alice.save()
        self.bob.first_name = 'Bob Display'; self.bob.save()
        self.add_table(True)
        result = self.publish(); self.assertEqual(result.status_code, 200, result.content)
        self.ex = self.saved_experiment(result.json())
        self.agent, token = issue_agent(self.bob, 'Reviewer', [self.pid])
        self.agent_client = APIClient(); self.agent_client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.user_recipient = {'kind': 'user', 'id': f'human:{self.bob.pk}'}
        self.agent_recipient = {'kind': 'agent', 'id': f'agent:{self.agent.id}'}

    def change(self, command, client=None, branch='draft/charts', expected=None, key=None):
        return (client or self.client).post(self.url+'changes/', {
            'branch': branch, 'expected_head': expected or self.archive.head(branch)['id'],
            'note': 'Review experiment', 'command': command}, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def comment(self, **fields):
        return {'type': 'comment', 'target': {'kind': 'experiment', 'id': self.ex['id']}, 'body': 'Please review the results', **fields}

    def only_comment(self, record):
        return next(iter(record['state']['threads'].values()))['comments'][-1]

    def upload_paper(self, text):
        data = b'%PDF-1.4\n' + text.encode() + b'\n%%EOF'
        result = self.client.post(self.url+'manuscript/', {
            'branch': 'draft/charts', 'expected_head': self.archive.head('draft/charts')['id'], 'note': text,
            'file': SimpleUploadedFile('paper.pdf', data, content_type='application/pdf')}, HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code, 200, result.content)
        return result.json()

    def test_directory_is_paper_scoped_and_contains_no_credentials(self):
        outsider = get_user_model().objects.create_user('outsider')
        issue_agent(outsider, 'Hidden', [self.pid])
        issue_agent(self.bob, 'Other paper', [str(uuid4())])
        revoked, _ = issue_agent(self.bob, 'Revoked', [self.pid]); revoked.active = False; revoked.save()
        expired, _ = issue_agent(self.bob, 'Expired', [self.pid]); expired.expires_at = timezone.now()-timedelta(days=1); expired.save()
        for client in (self.client, self.reviewer, self.agent_client):
            result = client.get(self.url+'participants/')
            self.assertEqual(result.status_code, 200)
            items = result.json()
            self.assertEqual(items[0], {'kind': 'general', 'label': 'General'})
            self.assertCountEqual([p['label'] for p in items], ['General', 'alice', 'bob', 'root', 'Reviewer (bob)'])
            self.assertNotIn('token', result.content.decode())
            self.assertNotIn('expires_at', result.content.decode())
        stranger = APIClient(); stranger.force_login(outsider)
        self.assertEqual(stranger.get(self.url+'participants/').status_code, 404)
        self.assertEqual(APIClient().get(self.url+'participants/').status_code, 401)
        self.agent.paper_ids = []; self.agent.save()
        self.assertEqual(self.agent_client.get(self.url+'participants/').status_code, 404)

    def test_server_attribution_replies_and_shared_visibility(self):
        response = self.change(self.comment(recipient={**self.agent_recipient, 'label': 'Fake', 'owner_username': 'root'}, actor={'username': 'root'}))
        self.assertEqual(response.status_code, 200, response.content)
        record = response.json(); comment = self.only_comment(record)
        self.assertEqual(comment['actor']['username'], 'alice')
        self.assertEqual(comment['recipient']['label'], 'Reviewer (bob)')
        thread = next(iter(record['state']['threads']))
        reply = self.change({'type': 'comment', 'thread_id': thread, 'body': 'Reviewed', 'recipient': {'kind': 'user', 'id': f'human:{self.alice.pk}'}}, client=self.agent_client)
        self.assertEqual(reply.status_code, 200, reply.content)
        answer = self.only_comment(reply.json())
        self.assertEqual(answer['actor']['name'], 'Reviewer')
        self.assertEqual(answer['actor']['owner_username'], 'bob')
        self.assertEqual(answer['recipient']['username'], 'alice')
        general = self.change({'type': 'comment', 'thread_id': thread, 'body': 'For everyone'}, client=self.reviewer)
        self.assertEqual(general.status_code, 200, general.content)
        self.assertEqual(self.only_comment(general.json())['recipient'], {'kind': 'general', 'label': 'General'})
        for client in (self.client, self.reviewer, self.root_client, self.agent_client):
            self.assertEqual(client.get(self.url+'?branch=draft/charts').json()['state']['threads'], general.json()['state']['threads'])

    def test_invalid_or_inaccessible_recipients_publish_nothing(self):
        outsider = get_user_model().objects.create_user('outsider')
        wrong, _ = issue_agent(self.bob, 'Wrong scope', [str(uuid4())])
        expired, _ = issue_agent(self.bob, 'Expired', [self.pid]); expired.expires_at = timezone.now()-timedelta(days=1); expired.save()
        revoked, _ = issue_agent(self.bob, 'Revoked', [self.pid]); revoked.active = False; revoked.save()
        inactive = get_user_model().objects.create_user('inactive', is_active=False)
        Membership.objects.create(paper_id=self.pid, user=inactive, role='reviewer')
        inactive_agent, _ = issue_agent(inactive, 'Inactive owner', [self.pid])
        bad = ['bob', [], {'kind': 'private'}, {'kind': 'general', 'id': 'human:1'},
               {'kind': 'user', 'id': f'human:{outsider.pk}'}, {'kind': 'user', 'id': f'human:{inactive.pk}'},
               {'kind': 'agent', 'id': f'agent:{uuid4()}'}, {'kind': 'user', 'id': self.agent_recipient['id']},
               *({'kind': 'agent', 'id': f'agent:{a.id}'} for a in [wrong, expired, revoked, inactive_agent])]
        before = self.archive.export()
        for recipient in bad:
            with self.subTest(recipient=recipient):
                response = self.change(self.comment(recipient=recipient))
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(self.archive.export(), before)

    def test_retry_and_history_preserve_names_after_rename_and_revocation(self):
        command = self.comment(recipient=self.agent_recipient)
        key = str(uuid4()); expected = self.archive.head('draft/charts')['id']
        first = self.change(command, key=key, expected=expected).json()
        self.agent.name = 'Renamed'; self.agent.active = False; self.agent.save()
        self.bob.username = 'renamed_bob'; self.bob.save()
        retry = self.change(command, key=key, expected=expected)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json(), first)
        self.assertEqual(self.only_comment(first)['recipient']['label'], 'Reviewer (bob)')
        self.assertEqual(self.change(command).status_code, 400)
        self.assertEqual(self.archive.head('draft/charts')['id'], first['id'])
        validate_state(first['state'])  # Retained history does not depend on current access.

    def test_one_git_snapshot_restores_paper_charts_tables_comments_and_recipients(self):
        self.upload_paper('First manuscript')
        before = self.archive.head('draft/charts'); count = len(self.archive.records())
        response = self.change(self.comment(recipient=self.user_recipient))
        self.assertEqual(response.status_code, 200, response.content)
        original = response.json()
        self.assertEqual(len(self.archive.records()), count+1)
        self.assertEqual(original['parent'], before['id'])
        for field in ('title', 'manuscript', 'artifacts', 'experiments', 'tabs'):
            self.assertEqual(original['state'][field], before['state'][field])
        self.assertNotEqual(original['git_commit'], before['git_commit'])
        thread = next(iter(original['state']['threads']))
        self.assertEqual(self.change({'type': 'comment', 'thread_id': thread, 'body': 'Later reply', 'recipient': self.agent_recipient}).status_code, 200)
        changed = copy.deepcopy(self.ex)
        section = changed['evidence']['subsections'][0]
        section['tables'][0]['rows'][0][1] = '0.9'
        section['charts'][0]['figure'] = self.file('new.png', self.png('red'))
        changed['summary'] = 'Later experiment'
        replacement = self.publish(changed, uploads=self.uploads[-1:])
        self.assertEqual(replacement.status_code, 200, replacement.content)
        self.upload_paper('Later manuscript')
        self.assertEqual(self.change({'type': 'metadata', 'title': 'Later title'}).status_code, 200)
        head = self.archive.head('draft/charts')
        historical = self.client.get(self.url+f'?branch=draft/charts&commit={original["id"]}').json()
        self.assertEqual(historical['state'], original['state'])
        self.assertNotEqual(head['state']['manuscript'], historical['state']['manuscript'])
        self.assertNotEqual(head['state']['experiments'], historical['state']['experiments'])
        self.assertEqual(len(historical['state']['threads'][thread]['comments']), 1)
        self.assertEqual(self.only_comment(historical)['recipient']['username'], 'bob')
        repo = self.archive.private / f'{self.pid}.git'
        git_state = json.loads(subprocess.check_output(['git', '--git-dir', str(repo), 'show', original['git_commit']+':workspace.json']))
        self.assertEqual(git_state, original['state'])
        restored = self.archive.fork('restore/review', original['id'], 'draft/charts', head['id'], original['actor'], 'Restore whole snapshot', str(uuid4()))
        self.assertEqual(restored['state'], original['state'])
        bundle = self.archive.export()
        shutil.rmtree(repo); self.archive.rebuild_git()
        self.assertEqual(self.archive.export(), bundle)
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored', PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            Archive.restore_bundle(bundle)
            self.assertEqual(Archive(self.pid).export(), bundle)

    def test_merge_and_legacy_comments_preserve_recipients(self):
        first = self.change(self.comment()).json(); base = first['state']
        thread = next(iter(base['threads']))
        legacy = copy.deepcopy(base); del legacy['threads'][thread]['comments'][0]['recipient']
        validate_state(legacy)
        left = self.change({'type': 'comment', 'thread_id': thread, 'body': 'To user', 'recipient': self.user_recipient}).json()['state']
        self.archive.fork('other', first['id'], 'draft/charts', self.archive.head('draft/charts')['id'], first['actor'], 'Fork', str(uuid4()))
        right = self.change({'type': 'comment', 'thread_id': thread, 'body': 'To agent', 'recipient': self.agent_recipient}, branch='other').json()['state']
        merged, conflicts = merge_states(base, left, right)
        self.assertEqual(conflicts, [])
        self.assertCountEqual([c['recipient']['kind'] for c in merged['threads'][thread]['comments']], ['general', 'user', 'agent'])
        validate_state(merged)
        bad = copy.deepcopy(merged); bad['threads'][thread]['comments'][-1]['recipient']['kind'] = 'private'
        with self.assertRaises(ArchiveError): validate_state(bad)
        self.assertNotIn('recipient', legacy['threads'][thread]['comments'][0])

    def test_stale_comments_and_master_permissions_do_not_write(self):
        before = self.archive.head('draft/charts')
        first = self.change({'type': 'metadata', 'title': 'Updated content'}).json()
        self.assertEqual(self.change(self.comment(body='Stale'), expected=before['id']).status_code, 409)
        self.assertEqual(self.archive.head('draft/charts')['id'], first['id'])
        self.assertEqual(self.change(self.comment(), branch='master').status_code, 403)
        self.assertEqual(self.archive.head()['id'], self.initial['id'])
