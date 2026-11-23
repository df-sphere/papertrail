"""Publish the requested synthetic examples on an editable demo branch."""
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


class Command(BaseCommand):
    help = 'Add reproducible synthetic chart examples to demo/charts; never reset or overwrite existing work.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Chart fixtures are disabled in production')
        try:
            fixture = json.loads((settings.RUNTIME/'demo-access.json').read_text())
            paper_id = fixture['paper_ids'][0]
            user = get_user_model().objects.get(username='alice', is_active=True)
        except (OSError, ValueError, KeyError, IndexError, get_user_model().DoesNotExist) as error:
            raise CommandError('Run dev.sh setup to create the synthetic demo first') from error
        if not Membership.objects.filter(paper_id=paper_id, user=user, role='owner').exists():
            raise CommandError('The demo owner no longer has owner access')
        archive = Archive(paper_id)
        records = archive.records()
        if not archive.head(records=records)['state'].get('synthetic'):
            raise CommandError('Chart fixtures may only be added to a synthetic demo paper')
        def identity(name):
            return str(uuid5(NAMESPACE_URL, f'papertrail:chart-demo-v1:{paper_id}:{name}'))
        request_id = identity('publish')
        previous = next((record for record in records if record['request_id'] == request_id), None)
        if previous:
            self.stdout.write('Synthetic chart examples already published on demo/charts; current edits are retained.')
            return
        actor = {'id': f'human:{user.pk}', 'kind': 'human', 'label': user.get_full_name() or user.username,
                 'owner_id': str(user.pk), 'owner_name': user.get_full_name() or user.username, 'deletion_admin': False}
        branch = 'demo/charts'
        if branch not in branch_heads(records):
            master = archive.head(records=records)
            archive.fork(branch, master['id'], 'master', master['id'], actor, 'Create a working branch for synthetic chart examples', identity('branch'))
        source = settings.BASE_DIR/'examples'/'charts'
        module = runpy.run_path(str(source/'plot_demo.py'))
        generated = module['generate'](source/'results.csv', settings.RUNTIME/'chart-examples')
        uploads = []
        def attach(path):
            data = path.read_bytes(); key = fingerprint(data)
            uploads.append({'sha256': key, 'content_base64': base64.b64encode(data).decode()})
            return {'name': path.name, 'sha256': key}
        figures = {path.stem: attach(path) for path in generated}
        script, inputs = attach(source/'plot_demo.py'), attach(source/'results.csv')
        reproduction = identity('recipe')
        evidence = {'subsections': [
            {'id': identity('method'), 'title': 'How to use this example', 'explanation': 'All values are invented. Use Edit experiment to change text, add or reorder subsections, replace figures and review the diff before saving one commit.', 'charts': []},
            {'id': identity('convergence'), 'title': 'Convergence', 'explanation': 'Two synthetic curves illustrate the chart and reproduction workflow. They are not measurements from a training run.', 'charts': [
                {'id': identity('loss'), 'title': 'Illustrative training loss', 'explanation': 'The trial curve decreases faster in these invented values. This is an interface example, not evidence of model improvement.', 'figure': figures['loss'], 'reproduction_id': reproduction}]},
            {'id': identity('validation'), 'title': 'Validation', 'explanation': 'The same plotting script and CSV input generate both figures.', 'charts': [
                {'id': identity('accuracy'), 'title': 'Illustrative validation accuracy', 'explanation': 'Accuracy is shown as a fraction. These synthetic curves do not establish generalization or scientific validity.', 'figure': figures['accuracy'], 'reproduction_id': reproduction}]},
        ], 'reproductions': {reproduction: {
            'title': 'Synthetic curves from CSV', 'command': 'python plot_demo.py --input results.csv --output-dir .',
            'environment': 'Python 3.13; reportlab 4.5.1', 'parameters': 'No randomness. All eight rows are supplied in results.csv. Deterministic PDF metadata enabled.',
            'files': [{**script, 'role': 'script'}, {**inputs, 'role': 'input'}], 'references': [],
        }}}
        record = commit_experiment(archive, branch, archive.head(branch)['id'], actor,
            'Add synthetic chart editing examples with scripts and inputs', request_id,
            {'title': 'Synthetic chart editing example', 'question': 'How do subsections, charts and reproduction files follow a saved experiment?',
             'summary': 'Two clearly labeled synthetic charts share one script and CSV input. This example is safe to edit on the demo/charts branch.',
             'conclusions': 'Use this fixture to test editing and historical restoration. It supports no research claim.', 'evidence': evidence}, uploads)
        self.stdout.write(f'Added synthetic chart examples: paper {paper_id}, branch {branch}, commit {record["id"][:12]}')
