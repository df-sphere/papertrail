import copy
import io
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4
from django.core.management import call_command
from django.test import TestCase, SimpleTestCase, override_settings
from .archive import Archive, ArchiveError
from .merging import merge_states, validate_state
from .tables import parse_csv, table_data
from . import test_evidence as evidence_tests
from .tests import RuntimeMixin


class CSVTests(SimpleTestCase):
    def test_quoted_unicode_precision_and_missing_values(self):
        columns, rows = parse_csv('\ufeffID,Description,Value\r\n001,"α, β",0.123456789012345678\r\n002,"line one\nline ""two""",\r\n')
        self.assertEqual(columns[0], {'name': 'ID', 'unit': ''})
        self.assertEqual(rows, [['001', 'α, β', '0.123456789012345678'], ['002', 'line one\nline "two"', '']])

    def test_malformed_and_bounded_tables(self):
        for text in ('', 'a,b', 'a,a\n1,2\n', 'a,b\n1\n', 'a\n"unclosed', 'a\n"value"bad\n', 'a\n\x00\n', 'a\n' + 'x'*2001, 'a\n' + '1\n'*201, ','.join(str(i) for i in range(21))+'\n'+','.join('1' for _ in range(21)), 'a\n' + 'α'*64001):
            with self.subTest(text=text[:40]), self.assertRaises(ArchiveError):
                parse_csv(text)
        for rows in ([[1]], [[None]], 'bad', [[]]):
            with self.assertRaises(ArchiveError):
                table_data([{'name': 'Value'}], rows)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TableCommitTests(RuntimeMixin, TestCase):
    prepare_evidence = evidence_tests.EvidenceTests.prepare_evidence
    png = evidence_tests.EvidenceTests.png
    file = evidence_tests.EvidenceTests.file
    publish = evidence_tests.EvidenceTests.publish
    saved_experiment = evidence_tests.EvidenceTests.saved_experiment

    def setUp(self):
        super().setUp()
        self.prepare_evidence()

    def add_table(self, generated=False):
        table = {'id': str(uuid4()), 'title': 'Synthetic summary', 'explanation': 'Literal values',
                 'columns': [{'name': 'Model', 'unit': ''}, {'name': 'Loss', 'unit': 'a.u.'}],
                 'rows': [['001', '0.123456789012345678'], ['002', '']],
                 'source': {'kind': 'generated' if generated else 'imported', 'name': 'summary.csv', 'csv': 'Model,Loss\r\n001,0.123456789012345678\r\n002,\r\n'},
                 'reproduction_id': self.rep_id if generated else ''}
        self.experiment['evidence']['subsections'][0]['tables'] = [table]
        return table

    def test_complete_table_save_edit_remove_history_and_export(self):
        table = self.add_table(True)
        before = len(self.archive.records())
        first_response = self.publish(); self.assertEqual(first_response.status_code, 200, first_response.content)
        first = first_response.json(); ex = self.saved_experiment(first)
        self.assertEqual(len(self.archive.records()), before + 1)
        self.assertEqual(ex['evidence']['subsections'][0]['tables'], [table])
        changed = copy.deepcopy(ex); changed_table = changed['evidence']['subsections'][0]['tables'][0]
        changed_table['rows'][0][1] = '0.9'; changed_table['columns'].append({'name': 'Note', 'unit': ''})
        for row in changed_table['rows']: row.append('manual')
        second = self.publish(changed, uploads=[])
        self.assertEqual(second.status_code, 200, second.content)
        saved = self.saved_experiment(second.json())
        self.assertEqual(saved['evidence']['subsections'][0]['tables'][0]['source'], table['source'])
        saved['evidence']['subsections'][0]['tables'] = []
        self.assertEqual(self.publish(saved, uploads=[]).status_code, 200)
        old = self.client.get(self.url+f'?branch=draft/charts&commit={first["id"]}').json()
        self.assertEqual(self.saved_experiment(old), ex)
        exported = self.archive.export()
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored', PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            Archive.restore_bundle(exported)
            self.assertEqual(Archive(self.pid).export(), exported)

    @override_settings(ALLOW_LOCAL_GIT_REMOTES=True)
    def test_upstream_roundtrip_keeps_tables_chart_script_inputs_and_comment_together(self):
        from . import upstream
        from .papers import read_repository
        from .models import PaperUpstream
        remote = Path(self.temp.name) / 'evidence-upstream.git'
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
        upstream.configure(self.archive, str(remote))
        self.add_table(True)
        response = self.publish()
        self.assertEqual(response.status_code, 200, response.content)
        record = response.json()
        self.assertEqual(PaperUpstream.objects.get(paper_id=self.pid).requested_sequence, record['sequence'])
        response = self.client.post(self.url+'changes/', {'branch':'draft/charts', 'expected_head':record['id'],
            'note':'Review evidence', 'command':{'type':'comment','body':'The chart and table support this paper'}},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        comment = response.json()
        upstream.run_due()
        self.assertEqual(upstream.branch_statuses(self.archive, self.archive.records())['draft/charts']['state'], 'synchronized')
        remote_state = json.loads(subprocess.check_output(['git','--git-dir',str(remote),'show','refs/heads/draft/charts:workspace.json']))
        self.assertEqual(remote_state, record['state'])
        self.assertEqual(len(remote_state['artifacts']), 3)
        restored = read_repository(remote)
        discussions = restored.pop('discussions')
        self.assertEqual(restored, self.archive.export())
        self.assertEqual(discussions['events'][-1]['thread'], comment['event']['thread'])

    def test_invalid_tables_and_missing_recipe_publish_nothing(self):
        table = self.add_table(True)
        variants = []
        for field, value in [('rows', [['bad']]), ('columns', [{'name': ''}]), ('source', {'name': 'x.csv', 'kind': 'generated', 'csv': 'bad'}), ('reproduction_id', ''), ('reproduction_id', str(uuid4()))]:
            ex = copy.deepcopy(self.experiment); ex['evidence']['subsections'][0]['tables'][0][field] = value; variants.append(ex)
        ex = copy.deepcopy(self.experiment); ex['evidence']['subsections'][0]['tables'] *= 2; variants.append(ex)
        ex = copy.deepcopy(self.experiment); ex['evidence']['subsections'][0]['tables'][0]['id'] = self.chart_id; variants.append(ex)
        before = self.archive.export()
        for ex in variants:
            response = self.publish(ex)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(self.archive.export(), before)

    def test_manual_table_needs_no_files_and_generic_updates_validate(self):
        table = self.add_table(); table['source'] = None
        self.experiment['evidence']['subsections'][0]['charts'] = []
        self.experiment['evidence']['reproductions'] = {}
        result = self.publish(uploads=[])
        self.assertEqual(result.status_code, 200, result.content)
        ex = self.saved_experiment(result.json()); ex['evidence']['subsections'][0]['tables'][0]['rows'] = [[1, 2]]
        invalid = self.client.post(self.url+'changes/', {'branch': 'draft/charts', 'expected_head': result.json()['id'], 'note': 'Invalid table', 'command': {'type': 'experiment', **ex}}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.archive.head('draft/charts')['id'], result.json()['id'])
        self.assertEqual(self.publish(branch='master', uploads=[]).status_code, 403)

    def test_tables_and_recipes_conflict_together_and_old_schema_is_stable(self):
        legacy = self.publish().json(); ex_id = self.saved_experiment(legacy)['id']
        validate_state(legacy['state'])
        self.assertNotIn('tables', legacy['state']['experiments'][ex_id]['evidence']['subsections'][0])
        base = legacy['state']; left, right = copy.deepcopy(base), copy.deepcopy(base)
        table = self.add_table(True)
        left['experiments'][ex_id]['evidence']['subsections'][0]['tables'] = [table]
        right['experiments'][ex_id]['evidence']['reproductions'][self.rep_id]['command'] = 'python new.py'
        _, conflicts = merge_states(base, left, right)
        self.assertEqual(len(conflicts), 1)
        resolved, _ = merge_states(base, left, right, {conflicts[0]['id']: {'choice': 'target', 'actor': {'kind': 'human'}}})
        validate_state(resolved)
        self.assertEqual(resolved['experiments'][ex_id]['evidence'], left['experiments'][ex_id]['evidence'])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TableDemoTests(RuntimeMixin, TestCase):
    def test_paired_demo_retains_existing_edits_and_reproduces_table(self):
        runtime = Path(self.temp.name)
        with override_settings(RUNTIME=runtime, DEBUG=True):
            call_command('seed_demo', stdout=io.StringIO())
            fixture = json.loads((runtime/'demo-access.json').read_text())
            archive = Archive(fixture['paper_ids'][0]); master = archive.head()
            call_command('seed_chart_demo', stdout=io.StringIO())
            original = archive.head('demo/charts')['state']['experiments']
            call_command('seed_table_demo', stdout=io.StringIO())
            head = archive.head('demo/charts')
            self.assertEqual(archive.head(), master)
            for key, ex in original.items(): self.assertEqual(head['state']['experiments'][key], ex)
            ex = next(ex for ex in head['state']['experiments'].values() if ex['title'] == 'Two charts and an editable table')
            self.assertEqual(len(ex['evidence']['subsections'][0]['charts']), 2)
            table = ex['evidence']['subsections'][1]['tables'][0]
            work = runtime/'table-reproduce'; work.mkdir()
            recipe = ex['evidence']['reproductions'][table['reproduction_id']]
            for file in recipe['files']: (work/file['name']).write_bytes(archive.artifact(file['sha256']))
            subprocess.run([sys.executable, str(work/'summarize_demo.py'), '--input', str(work/'results.csv'), '--output', str(work/'summary.csv')], check=True, capture_output=True)
            self.assertEqual((work/'summary.csv').read_bytes().decode(), table['source']['csv'])
            call_command('seed_table_demo', stdout=io.StringIO())
            self.assertEqual(archive.head('demo/charts'), head)
