"""A separate, repeatable local example; never rewrite an existing paper."""
import io
import json
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from workspace.archive import Archive, fingerprint, immutable_write, initial_state
from workspace.discussions import write
from workspace.models import Membership
from workspace.views import index_record


TITLE = 'Paper comments — three-page demo'


def demo_id(base_paper):
    return str(uuid5(NAMESPACE_URL, f'papertrail:annotation-demo-v1:{base_paper}'))


def document():
    """Return deterministic PDF bytes and locations derived from its drawing coordinates."""
    buffer = io.BytesIO()
    pdf = Canvas(buffer, pagesize=(612, 792), invariant=1)
    pdf.setTitle(TITLE)
    anchors = []

    def text_anchor(page, y, quote, comment):
        pdf.setFont('Times-Roman', 12)
        pdf.drawString(58, y, quote)
        anchors.append(({'kind': 'text', 'page': page, 'quote': quote,
            'rects': [{'x': 58 / 612, 'y': (792-y-12) / 792,
                       'width': stringWidth(quote, 'Times-Roman', 12) / 612, 'height': 16 / 792}]}, comment))

    for page, heading in enumerate(('1. Research question', '2. Illustrative results', '3. Conclusions'), 1):
        pdf.setFillColorRGB(.12, .25, .25)
        pdf.setFont('Helvetica', 9)
        pdf.drawString(58, 745, 'SYNTHETIC DEMONSTRATION / NOT RESEARCH EVIDENCE')
        pdf.setFont('Times-Bold', 25)
        pdf.drawString(58, 690, heading)
        pdf.setFont('Times-Roman', 12)
        if page == 1:
            pdf.drawString(58, 648, 'Use this paper to explore comments across three pages.')
            text_anchor(page, 600, 'The sampling protocol should describe both locations.',
                'Demo comment 1: please describe how the two locations were selected. This passage is on page 1.')
            for n, line in enumerate((
                'Try the numbered marker at the right edge of this passage.',
                'Its discussion is highlighted and uses the same number.',
                'In the discussion, click number 4 or Show on paper to jump to page 3.',
                'The page arrows also let you browse without changing the selected comment.',
            )):
                pdf.drawString(58, 548 - n*24, line)
        elif page == 2:
            pdf.drawString(58, 648, 'Figure 1. Invented measurements for interface testing only.')
            pdf.setStrokeColorRGB(.25, .4, .4)
            pdf.line(90, 360, 510, 360)
            pdf.line(90, 360, 90, 590)
            for x, h, name, value in ((165, 110, 'Location A', '11'), (345, 180, 'Location B', '18')):
                pdf.setFillColorRGB(.3, .55, .48)
                pdf.rect(x, 360, 80, h, fill=1, stroke=0)
                pdf.setFillColorRGB(.12, .25, .25)
                pdf.drawString(x, 340, name)
                pdf.drawString(x+30, 370+h, value)
            anchors.append(({'kind': 'area', 'page': 2, 'rects': [
                {'x': 80/612, 'y': (792-600)/792, 'width': 440/612, 'height': 280/792}]},
                'Demo comment 2: add units and uncertainty to this figure before interpreting it. This area is on page 2.'))
            text_anchor(page, 280, 'These invented values do not establish a scientific result.',
                'Demo comment 3: retain this limitation next to the figure. This second comment is also on page 2.')
        else:
            pdf.drawString(58, 648, 'This document illustrates navigation, not a research finding.')
            text_anchor(page, 600, 'A real conclusion requires reproducible measurements.',
                'Demo comment 4: link the final claim to reproducible inputs. Click comment 1 to return to page 1.')
            pdf.drawString(58, 548, 'You can add a passage or area comment to any page.')
            pdf.drawString(58, 524, 'Posting a comment does not create a paper commit.')
        pdf.setFont('Helvetica', 9)
        pdf.drawString(58, 40, f'Papertrail / comment navigation example                                       {page} / 3')
        pdf.showPage()
    pdf.save()
    return buffer.getvalue(), anchors


class Command(BaseCommand):
    help = 'Create a separate three-page synthetic paper with four database comments (local demo only).'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Annotation fixtures are disabled in production')
        try:
            fixture = json.loads((settings.RUNTIME / 'demo-access.json').read_text())
            base = fixture['paper_ids'][0]
            users = {name: get_user_model().objects.get(username=name, is_active=True)
                     for name in ('root', 'alice', 'professor')}
            if not users['root'].is_superuser or not Archive(base).head()['state'].get('synthetic'):
                raise ValueError('Expected the original synthetic demo')
            if not all(Membership.objects.filter(paper_id=base, user=u).exists() for u in users.values()):
                raise ValueError('Demo membership changed')
        except (OSError, ValueError, KeyError, IndexError, get_user_model().DoesNotExist) as error:
            raise CommandError('An intact local synthetic demo is required; no accounts are created or changed.') from error
        paper_id = demo_id(base)
        archive = Archive(paper_id)
        identity = lambda name: str(uuid5(NAMESPACE_URL, f'{paper_id}:{name}'))
        user = users['root']
        actor = {'id': f'human:{user.pk}', 'kind': 'human', 'label': user.get_full_name() or user.username,
                 'owner_id': str(user.pk), 'owner_name': user.get_full_name() or user.username, 'deletion_admin': True}
        records = archive.records()
        if records and records[0]['request_id'] != identity('create'):
            raise CommandError('The example identifier is already in use; no existing work was changed.')
        if not records:
            state = initial_state(TITLE, 'Four sample comments across three pages. Click matching numbers to navigate between the manuscript and its discussions.', True)
            record = archive.publish(None, identity('create'), actor, 'Create a separate synthetic annotation example',
                                     {'type': 'create', 'state': state}, initial=state)
            for name, member in users.items():
                Membership.objects.get_or_create(paper_id=paper_id, user=member,
                    defaults={'role': 'owner' if name in ('root', 'alice') else 'editor'})
        else:
            record = archive.head(records=records)
        data, anchors = document()
        published = next((r for r in records if r['request_id'] == identity('manuscript')), None)
        if published is None:
            if record['request_id'] != identity('create'):
                raise CommandError('The unfinished example has been edited; refusing to replace its manuscript.')
            digest = fingerprint(data)
            immutable_write(archive.path / 'artifacts' / digest, data)
            published = archive.publish(record['id'], identity('manuscript'), actor, 'Attach the three-page navigation example',
                {'type': 'manuscript', 'artifact': {'sha256': digest, 'size': len(data),
                    'name': 'three-page-comments.pdf', 'media_type': 'application/pdf'}})
        index_record(archive.head())
        for number, (anchor, body) in enumerate(anchors, 1):
            write(archive, 'master', published['id'], {'type': 'comment', 'target': {'kind': 'paper', 'id': 'paper'},
                  'body': body, 'anchor': anchor}, actor, identity(f'comment-{number}'))
        self.stdout.write(f'Example available: {TITLE}; paper {paper_id}, master. Existing edits and comments retained.')
