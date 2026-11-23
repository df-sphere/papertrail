"""Add the requested paired charts and editable table without overwriting edits."""
import base64
import json
import runpy
from uuid import NAMESPACE_URL, uuid5
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from workspace.archive import Archive, branch_heads, fingerprint
from workspace.evidence import commit_experiment
from workspace.models import Membership
from workspace.tables import parse_csv


class Command(BaseCommand):
    help = 'Add one repeat-safe paired-chart/table example to demo/charts.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Table fixtures are disabled in production')
        try:
            fixture = json.loads((settings.RUNTIME / 'demo-access.json').read_text())
            paper_id = fixture['paper_ids'][0]
            user = get_user_model().objects.get(username='alice', is_active=True)
        except (OSError, ValueError, KeyError, IndexError, get_user_model().DoesNotExist) as error:
            raise CommandError('Run dev.sh setup to prepare the demo first') from error
        archive = Archive(paper_id)
        if not Membership.objects.filter(paper_id=paper_id, user=user, role='owner').exists() or not archive.head()['state'].get('synthetic'):
            raise CommandError('This fixture requires the synthetic paper and its demo owner')
        def identity(name):
            return str(uuid5(NAMESPACE_URL, f'papertrail:table-demo-v1:{paper_id}:{name}'))
        records = archive.records()
        if any(record['request_id'] == identity('publish') for record in records):
            self.stdout.write('Paired charts and table already published on demo/charts; edits retained.')
            return
        actor = {'id': f'human:{user.pk}', 'kind': 'human', 'label': user.get_full_name() or user.username,
                 'owner_id': str(user.pk), 'owner_name': user.get_full_name() or user.username, 'deletion_admin': False}
        branch = 'demo/charts'
        if branch not in branch_heads(records):
            master = archive.head()
            archive.fork(branch, master['id'], 'master', master['id'], actor, 'Create a working branch for table examples', identity('branch'))
        source = settings.BASE_DIR / 'examples' / 'charts'
        output = settings.RUNTIME / 'table-examples'
        # Only trusted repository-owned example generators execute during setup.
        figures = runpy.run_path(str(source / 'plot_demo.py'))['generate'](source / 'results.csv', output)
        summary = runpy.run_path(str(source / 'summarize_demo.py'))['summarize'](source / 'results.csv', output / 'summary.csv')
        csv = summary.read_bytes().decode('utf-8')
        columns, rows = parse_csv(csv)
        columns[1]['unit'] = 'arbitrary units'; columns[2]['unit'] = 'fraction'
        uploads = []
        def attach(path):
            data = path.read_bytes(); key = fingerprint(data)
            uploads.append({'sha256': key, 'content_base64': base64.b64encode(data).decode()})
            return {'name': path.name, 'sha256': key}
        recipe = identity('recipe')
        charts = [{'id': identity(path.stem), 'title': 'Training loss' if path.stem == 'loss' else 'Validation accuracy',
                   'explanation': 'Invented values for testing the compact and expanded chart layouts.',
                   'figure': attach(path), 'reproduction_id': recipe} for path in figures]
        files = [{**attach(source / name), 'role': role} for name, role in [('plot_demo.py', 'script'), ('summarize_demo.py', 'script'), ('results.csv', 'input')]]
        evidence = {'subsections': [
            {'id': identity('pair'), 'title': 'Two charts together', 'explanation': 'Compact previews appear side by side on wider screens. Click either chart to expand it, then use its Collapse button to return to the compact view.', 'charts': charts},
            {'id': identity('table-section'), 'title': 'Editable result table', 'explanation': 'This generated summary uses the final row of the same invented input data. Try editing a cell; the original CSV remains available.', 'charts': [],
             'tables': [{'id': identity('table'), 'title': 'Synthetic final-epoch summary', 'explanation': 'Illustrative values only; no research claim.', 'columns': columns, 'rows': rows,
                         'source': {'kind': 'generated', 'name': 'summary.csv', 'csv': csv}, 'reproduction_id': recipe}]}],
            'reproductions': {recipe: {'title': 'Synthetic charts and summary', 'command': 'python plot_demo.py --input results.csv --output-dir .\npython summarize_demo.py --input results.csv --output summary.csv',
                                      'environment': 'Python 3.13; reportlab 4.5.1', 'parameters': 'No randomness; synthetic input values only.', 'files': files, 'references': []}}}
        record = commit_experiment(archive, branch, archive.head(branch)['id'], actor,
            'Add paired synthetic charts and an editable summary table', identity('publish'),
            {'title': 'Two charts and an editable table', 'question': 'How do compact figures and editable tables work together?',
             'summary': 'Two figures share one subsection; a native table shows their final values. All data is synthetic.',
             'conclusions': 'Interface example only. Edit, compare and save on demo/charts.', 'evidence': evidence}, uploads)
        self.stdout.write(f'Added paired charts and editable table: paper {paper_id}, branch {branch}, commit {record["id"][:12]}')
