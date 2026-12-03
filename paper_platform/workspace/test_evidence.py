import base64
import copy
import io
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from PIL import Image
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .archive import Archive, ArchiveError, canonical, fingerprint
from .auth import issue_agent
from .evidence import MAX_FILE, clean_evidence, decode_uploads
from .merging import merge_states, validate_state
from .models import Membership
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EvidenceTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.prepare_evidence()

    def prepare_evidence(self):
        self.alice = get_user_model().objects.create_user('alice', password='test-password')
        self.root_user = get_user_model().objects.create_user('root', password='test-password', is_superuser=True)
        self.bob = get_user_model().objects.create_user('bob', password='test-password')
        self.client = APIClient(); self.client.force_login(self.alice)
        self.root_client = APIClient(); self.root_client.force_login(self.root_user)
        self.reviewer = APIClient(); self.reviewer.force_login(self.bob)
        self.pid = str(uuid4()); self.url = f'/api/papers/{self.pid}/'
        self.initial = self.seed_paper(self.alice, self.pid, 'Evidence paper')
        Membership.objects.create(paper_id=self.pid, user=self.root_user, role='owner')
        Membership.objects.create(paper_id=self.pid, user=self.bob, role='reviewer')
        self.client.post(self.url+'branches/', {'name': 'draft/charts', 'base_commit': self.initial['id'], 'expected_head': self.initial['id'], 'note': 'Work on charts'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.archive = Archive(self.pid)
        self.ex_id, self.sub_id, self.chart_id, self.rep_id = (str(uuid4()) for _ in range(4))
        self.uploads = []
        figure = self.file('loss.png', self.png('blue'))
        script = {**self.file('plot.py', b'print("Synthetic fixture; never execute this upload")\n'), 'role': 'script'}
        data = {**self.file('results.csv', b'epoch,loss\n1,0.8\n2,0.4\n'), 'role': 'input'}
        self.experiment = {'title': 'Synthetic convergence', 'question': 'Can a chart be reproduced?',
                           'summary': 'Two illustrative points', 'conclusions': 'Not scientific evidence',
                           'evidence': {'subsections': [{'id': self.sub_id, 'title': 'Convergence', 'explanation': 'Synthetic curves',
                               'charts': [{'id': self.chart_id, 'title': 'Training loss', 'explanation': 'Illustrative only', 'figure': figure, 'reproduction_id': self.rep_id}]}],
                               'reproductions': {self.rep_id: {'title': 'Plotting recipe', 'command': 'python plot.py results.csv',
                                   'environment': 'Python 3.13', 'parameters': 'No randomness', 'files': [script, data], 'references': []}}}}

    def png(self, color):
        stream = io.BytesIO(); Image.new('RGB', (8, 8), color).save(stream, format='PNG')
        return stream.getvalue()

    def file(self, name, data):
        key = fingerprint(data)
        self.uploads.append({'sha256': key, 'content_base64': base64.b64encode(data).decode()})
        return {'name': name, 'sha256': key}

    def publish(self, experiment=None, uploads=None, client=None, key=None, branch='draft/charts', expected=None):
        return (client or self.client).post(self.url+'experiments/', {
            'branch': branch, 'expected_head': expected or self.archive.head(branch)['id'],
            'note': 'Publish complete experiment evidence', 'experiment': experiment or self.experiment,
            'uploads': self.uploads if uploads is None else uploads}, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def saved_experiment(self, record):
        return next(iter(record['state']['experiments'].values()))

    def test_one_save_publishes_all_files_and_retries_exactly_once(self):
        before = len(self.archive.records()); key = str(uuid4())
        result = self.publish(key=key)
        self.assertEqual(result.status_code, 200, result.content)
        record = result.json(); ex = self.saved_experiment(record)
        self.assertEqual(len(self.archive.records()), before+1)
        self.assertEqual(len(record['state']['artifacts']), 3)
        chart = ex['evidence']['subsections'][0]['charts'][0]
        self.assertEqual(chart['figure']['media_type'], 'image/png')
        self.assertEqual(ex['summary'], self.experiment['summary'])
        self.assertEqual(self.publish(key=key).json()['id'], record['id'])
        self.assertEqual(len(self.archive.records()), before+1)
        self.assertEqual(self.archive.head()['id'], self.initial['id'])
        raw = self.client.get(self.url+'artifacts/'+chart['figure']['sha256']+'/?name=loss.png')
        self.assertEqual(raw.status_code, 200)
        self.assertEqual(raw['Content-Type'], 'image/png')
        self.assertEqual(raw.content, self.png('blue'))
        self.assertIn('inline', raw['Content-Disposition'])
        script = ex['evidence']['reproductions'][self.rep_id]['files'][0]
        downloaded = self.client.get(self.url+'artifacts/'+script['sha256']+'/?name=plot.py&download=1')
        self.assertIn('attachment', downloaded['Content-Disposition'])
        self.assertEqual(downloaded['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.client.get(self.url+'artifacts/'+script['sha256']+'/?name=../unsafe').status_code, 400)

    def test_incomplete_and_invalid_uploads_publish_nothing(self):
        variants = []
        missing_script = copy.deepcopy(self.experiment)
        missing_script['evidence']['reproductions'][self.rep_id]['files'].pop(0)
        variants.append((missing_script, self.uploads))
        missing_input = copy.deepcopy(self.experiment)
        missing_input['evidence']['reproductions'][self.rep_id]['files'].pop()
        variants.append((missing_input, self.uploads))
        missing_link = copy.deepcopy(self.experiment)
        missing_link['evidence']['subsections'][0]['charts'][0]['reproduction_id'] = str(uuid4())
        variants.append((missing_link, self.uploads))
        invalid_name = copy.deepcopy(self.experiment)
        invalid_name['evidence']['subsections'][0]['charts'][0]['figure']['name'] = '../image.png'
        variants.append((invalid_name, self.uploads))
        duplicate_id = copy.deepcopy(self.experiment)
        duplicate_id['evidence']['subsections'].append(copy.deepcopy(duplicate_id['evidence']['subsections'][0]))
        variants.append((duplicate_id, self.uploads))
        wrong_hash = copy.deepcopy(self.uploads); wrong_hash[0]['sha256'] = '0'*64
        variants.extend([(self.experiment, wrong_hash), (self.experiment, self.uploads[1:])])
        before = self.archive.export()
        for experiment, uploads in variants:
            with self.subTest(experiment=experiment['title'], uploads=len(uploads)):
                response = self.publish(experiment, uploads)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(self.archive.export(), before)
        self.assertFalse((self.archive.path/'artifacts').exists())

    def test_text_files_cannot_be_published_as_figures_and_images_are_bounded(self):
        changed = copy.deepcopy(self.experiment)
        changed['evidence']['subsections'][0]['charts'][0]['figure'] = self.experiment['evidence']['reproductions'][self.rep_id]['files'][0]
        self.assertEqual(self.publish(changed).status_code, 400)
        for data in (b'\x89PNG\r\n\x1a\ninvalid', b'%PDF-1.4 invalid', b'\xff\xd8invalid'):
            with self.assertRaises(ArchiveError):
                decode_uploads([{'sha256': fingerprint(data), 'content_base64': base64.b64encode(data).decode()}])
        with patch('workspace.evidence.MAX_FILE', 2):
            with self.assertRaises(ArchiveError): decode_uploads(self.uploads)

    def test_replace_remove_and_restore_keep_historical_figures_and_scripts(self):
        first = self.publish().json(); original = copy.deepcopy(self.saved_experiment(first))
        prior_bytes = {p: p.read_bytes() for p in (self.archive.path/'commits').glob('*.json')}
        self.uploads = []
        changed = copy.deepcopy(original)
        changed['evidence']['subsections'][0]['charts'][0].update(figure=self.file('loss-v2.png', self.png('red')), explanation='Updated interpretation')
        second = self.publish(changed).json()
        changed = copy.deepcopy(self.saved_experiment(second))
        changed['evidence']['subsections'][0]['charts'] = []
        changed['evidence']['reproductions'] = {}
        third = self.publish(changed, uploads=[]).json()
        self.assertEqual(self.saved_experiment(third)['evidence']['subsections'][0]['charts'], [])
        old = self.client.get(self.url+f'?branch=draft/charts&commit={first["id"]}').json()
        self.assertEqual(self.saved_experiment(old), original)
        old_figure = original['evidence']['subsections'][0]['charts'][0]['figure']['sha256']
        self.assertEqual(self.client.get(self.url+'artifacts/'+old_figure+'/').content, self.png('blue'))
        fork = self.client.post(self.url+'branches/', {'name': 'draft/restored-evidence', 'from_branch': 'draft/charts',
            'base_commit': first['id'], 'expected_head': third['id'], 'note': 'Restore earlier figures'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code, 201, fork.content)
        self.assertEqual(fork.json()['state'], first['state'])
        for path, data in prior_bytes.items(): self.assertEqual(path.read_bytes(), data)
        exported = self.archive.export()
        shutil.rmtree(self.archive.private/f'{self.pid}.git')
        self.archive.rebuild_git()
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored', PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            Archive.restore_bundle(exported)
            self.assertEqual(Archive(self.pid).export(), exported)

    def test_shared_recipe_text_only_sections_and_order_are_preserved(self):
        ex = copy.deepcopy(self.experiment)
        second = copy.deepcopy(ex['evidence']['subsections'][0]['charts'][0]); second.update(id=str(uuid4()), title='Second view')
        ex['evidence']['subsections'][0]['charts'].append(second)
        ex['evidence']['subsections'].insert(0, {'id': str(uuid4()), 'title': 'Method', 'explanation': 'No chart yet', 'charts': []})
        response = self.publish(ex)
        self.assertEqual(response.status_code, 200, response.content)
        evidence = self.saved_experiment(response.json())['evidence']
        self.assertEqual(len(evidence['reproductions']), 1)
        self.assertEqual(evidence['subsections'][0]['title'], 'Method')
        self.assertEqual(len(evidence['subsections'][1]['charts']), 2)

    def test_large_inputs_are_references_and_are_never_fetched(self):
        ex = copy.deepcopy(self.experiment)
        recipe = ex['evidence']['reproductions'][self.rep_id]
        recipe['files'].pop()
        recipe['references'] = [{'location': '/cluster/large-dataset.csv', 'sha256': 'a'*64, 'description': 'Versioned plotting input'}]
        with patch('urllib.request.urlopen', side_effect=AssertionError('No input fetching')):
            response = self.publish(ex, uploads=self.uploads[:2])
        self.assertEqual(response.status_code, 200, response.content)

    def test_stale_save_preserves_history_and_files(self):
        saved = self.publish().json()
        stale_head = saved['id']
        current = copy.deepcopy(self.saved_experiment(saved)); current['title'] = 'Current edit'
        self.assertEqual(self.publish(current, uploads=[]).status_code, 200)
        before = self.archive.export()
        changed = copy.deepcopy(self.saved_experiment(saved)); changed['title'] = 'Stale edit'
        response = self.publish(changed, uploads=[], expected=stale_head)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.archive.export(), before)
        self.assertEqual(self.publish(current, uploads=[]).status_code, 400)

    def test_permissions_and_agent_attribution_cover_file_publication(self):
        self.assertEqual(self.publish(client=self.reviewer).status_code, 403)
        self.assertEqual(self.publish(branch='master').status_code, 403)
        identity, token = issue_agent(self.root_user, 'RootAgent', [self.pid])
        agent = APIClient(); agent.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.publish(client=agent, branch='master').status_code, 403)
        identity.permissions = {'publish': 'allowed'}; identity.save(update_fields=['permissions'])
        self.assertEqual(self.publish(client=agent, branch='master').status_code, 200)
        self.assertEqual(self.publish(client=agent).status_code, 403)
        head = self.archive.head('draft/charts')
        fork = agent.post(self.url+'branches/', {'name': 'draft/agent', 'from_branch': 'draft/charts', 'base_commit': head['id'], 'expected_head': head['id'], 'note': 'Agent-owned evidence'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code, 201, fork.content)
        response = self.publish(client=agent, branch='draft/agent')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['actor']['kind'], 'agent')
        self.assertEqual(self.publish(client=self.root_client, branch='master').status_code, 200)
        stranger = get_user_model().objects.create_user('stranger')
        outsider = APIClient(); outsider.force_login(stranger)
        self.assertEqual(self.publish(client=outsider).status_code, 404)
        self.assertEqual(outsider.get(self.url+'artifacts/'+self.uploads[0]['sha256']+'/').status_code, 404)

    def test_unpublished_blobs_are_not_visible_after_publication_failure(self):
        with patch.object(Archive, 'append', side_effect=OSError('Injected publication failure')):
            with self.assertRaises(OSError): self.publish()
        self.assertEqual(len(self.archive.records()), 2)
        self.assertEqual(self.archive.export()['artifacts'], {})
        self.assertEqual(self.client.get(self.url+'artifacts/'+self.uploads[0]['sha256']+'/').status_code, 404)

    def test_evidence_merges_as_a_unit_to_keep_figure_and_recipe_together(self):
        record = self.publish().json(); base = record['state']; ex_id = self.saved_experiment(record)['id']
        left, right = copy.deepcopy(base), copy.deepcopy(base)
        left['experiments'][ex_id]['evidence']['subsections'][0]['charts'][0]['explanation'] = 'Left explanation'
        right['experiments'][ex_id]['evidence']['reproductions'][self.rep_id]['command'] = 'python plot.py --new'
        merged, conflicts = merge_states(base, left, right)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]['kind'], 'experiment-evidence')
        self.assertEqual(merged['experiments'][ex_id]['evidence'], left['experiments'][ex_id]['evidence'])
        resolutions = {conflicts[0]['id']: {'choice': 'source', 'actor': {'kind': 'human'}}}
        resolved, _ = merge_states(base, left, right, resolutions)
        validate_state(resolved)
        self.assertEqual(resolved['experiments'][ex_id]['evidence'], right['experiments'][ex_id]['evidence'])

    def test_legacy_experiment_edit_does_not_invent_evidence(self):
        legacy = {'type': 'experiment', 'title': 'Legacy metrics', 'question': 'Legacy question'}
        result = self.client.post(self.url+'changes/', {'branch': 'draft/charts', 'expected_head': self.archive.head('draft/charts')['id'],
            'note': 'Legacy experiment', 'command': legacy}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(result.status_code, 200, result.content)
        ex = self.saved_experiment(result.json())
        self.assertNotIn('evidence', ex)
        ex['summary'] = 'Edited legacy summary'
        saved = self.publish(ex, uploads=[])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertNotIn('evidence', self.saved_experiment(saved.json()))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DemoEvidenceTests(RuntimeMixin, TestCase):
    def test_demo_is_repeatable_preserves_master_and_files_reproduce_figures(self):
        runtime = Path(self.temp.name)
        with override_settings(RUNTIME=runtime, DEBUG=True):
            import json
            call_command('seed_demo', stdout=io.StringIO())
            fixture = json.loads((runtime/'demo-access.json').read_text())
            archive = Archive(fixture['paper_ids'][0]); master = archive.head()
            call_command('seed_chart_demo', stdout=io.StringIO())
            self.assertEqual(archive.head(), master)
            head = archive.head('demo/charts')
            ex = next(ex for ex in head['state']['experiments'].values() if ex['title'] == 'Synthetic chart editing example')
            recipe = next(iter(ex['evidence']['reproductions'].values()))
            count = len(archive.records())
            call_command('seed_chart_demo', stdout=io.StringIO())
            self.assertEqual(len(archive.records()), count)
            work = runtime/'reproduce'; work.mkdir()
            for file in recipe['files']:
                (work/file['name']).write_bytes(archive.artifact(file['sha256']))
            # This is the repository-owned synthetic fixture, not a user upload.
            subprocess.run([sys.executable, str(work/'plot_demo.py'), '--input', str(work/'results.csv'), '--output-dir', str(work)], check=True, capture_output=True)
            charts = [chart for section in ex['evidence']['subsections'] for chart in section['charts']]
            self.assertEqual(len(charts), 2)
            for chart in charts:
                self.assertEqual((work/chart['figure']['name']).read_bytes(), archive.artifact(chart['figure']['sha256']))
