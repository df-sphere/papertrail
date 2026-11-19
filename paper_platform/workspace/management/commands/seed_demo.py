import io
import json
import os
import secrets
from uuid import uuid4
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from reportlab.pdfgen import canvas
from workspace.archive import Archive, initial_state, fingerprint, immutable_write
from workspace.auth import issue_agent
from workspace.models import Membership
from workspace.views import index_record


class Command(BaseCommand):
    help = 'Create local synthetic fixtures and random credentials; never seeds production.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo seeding is disabled in production')
        credentials_path = settings.RUNTIME / 'demo-access.json'
        if credentials_path.exists():
            self.stdout.write(f'Demo already exists. Credentials remain in {credentials_path}')
            return
        if get_user_model().objects.filter(username__in=['alice', 'professor', 'root']).exists():
            raise CommandError('Demo names already exist; refusing to replace accounts')
        credentials = {}
        users = {}
        for username, label in [('alice', 'Alice Morgan'), ('professor', 'Sam Rivera'), ('root', 'Workspace administrator')]:
            password = secrets.token_urlsafe(18)
            users[username] = get_user_model().objects.create_user(username=username, password=password, first_name=label, is_superuser=username == 'root', is_staff=username == 'root')
            credentials[username] = password
        ids = []
        for title, description in [
            ('Measuring urban canopy cooling', 'A synthetic paper exploring how shade measurements inform neighborhood design.'),
            ('Reading rooms and public memory', 'An unrelated narrative-only paper demonstrating a workspace without experiments.')]:
            paper_id = str(uuid4())
            ids.append(paper_id)
            for username, user in users.items():
                Membership.objects.create(paper_id=paper_id, user=user, role='owner' if username in ('alice', 'root') else 'editor')
            actor = {'id': f'human:{users["alice"].pk}', 'kind': 'human', 'label': 'Alice Morgan', 'owner_id': str(users['alice'].pk), 'owner_name': 'Alice Morgan', 'deletion_admin': False}
            archive = Archive(paper_id)
            state = initial_state(title, description, True)
            record = archive.publish(None, str(uuid4()), actor, 'Created synthetic demonstration paper', {'type': 'create', 'state': state}, initial=state)
            def change(command, note):
                nonlocal record
                record = archive.publish(record['id'], str(uuid4()), actor, note, command)
            if len(ids) == 1:
                buffer = io.BytesIO()
                pdf = canvas.Canvas(buffer, pagesize=(612, 792))
                pdf.setTitle(title)
                pdf.setFillColorRGB(.18, .27, .29)
                pdf.setFont('Helvetica', 10)
                pdf.drawString(55, 740, 'SYNTHETIC DEMONSTRATION  /  WORKING PAPER 01')
                pdf.setFont('Times-Bold', 28)
                pdf.drawString(55, 675, 'Measuring urban')
                pdf.drawString(55, 642, 'canopy cooling')
                pdf.setFont('Helvetica', 11)
                pdf.drawString(55, 602, 'Alice Morgan and Sam Rivera  |  November 2026')
                y = 548
                for heading, lines in [('Abstract', ['This fictional study illustrates a collaborative paper workspace.', 'All measurements, people and results on this page are synthetic.', 'The example must not be cited as research evidence.']), ('1. Research question', ['How could repeatable shade measurements support the design', 'of cooler public spaces? We compare two illustrative surveys.']), ('2. Evidence and uncertainty', ['The example table contains invented values with explicit units.', 'Discussion threads preserve interpretation and unresolved questions.', 'A published result is not automatically a scientifically accepted result.']), ('3. Review notes', ['Confirm the sampling protocol before interpreting any comparison.', 'Keep the original data, code revision and result provenance together.'])]:
                    pdf.setFont('Times-Bold', 15); pdf.drawString(55, y, heading); y -= 26
                    pdf.setFont('Times-Roman', 12)
                    for line in lines:
                        pdf.drawString(55, y, line); y -= 19
                    y -= 24
                pdf.setFont('Helvetica', 9); pdf.drawString(55, 40, 'Illustrative fixture only                                       Papertrail / 1')
                pdf.save()
                data = buffer.getvalue(); digest = fingerprint(data)
                immutable_write(archive.path / 'artifacts' / digest, data)
                change({'type': 'manuscript', 'artifact': {'sha256': digest, 'size': len(data), 'name': 'synthetic-canopy-paper.pdf', 'media_type': 'application/pdf'}}, 'Attached the synthetic manuscript')
                change({'type': 'experiment', 'title': 'Illustrative shade survey', 'question': 'How do the two synthetic groups compare?', 'metrics': [{'name': 'Temperature difference', 'unit': '°C', 'reference': 'Synthetic open-sky baseline', 'group': group, 'aggregation': 'mean', 'run_id': run, 'value': value} for group, run, value in [('Canopy A', 'demo-01', -1.8), ('Canopy B', 'demo-02', -2.4)]]}, 'Added clearly labeled synthetic measurements')
                change({'type': 'comment', 'body': 'Can we describe the sampling protocol before interpreting the temperature comparison?'}, 'Opened a discussion about the sampling protocol')
                change({'type': 'task', 'title': 'Document the illustrative sampling protocol', 'owner': 'Alice Morgan'}, 'Added a follow-up task')
            index_record(record)
        credentials['paper_ids'] = ids
        credentials['agents'] = {}
        for username, name in [('alice', 'ResearchAgent'), ('professor', 'ReviewAgent')]:
            agent, token = issue_agent(users[username], name, ids)
            credentials['agents'][name] = token
        with os.fdopen(os.open(credentials_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
            json.dump(credentials, stream, indent=2)
        self.stdout.write(f'Created two synthetic papers, three humans and two scoped agents. Random credentials are in {credentials_path} (owner-readable only).')
