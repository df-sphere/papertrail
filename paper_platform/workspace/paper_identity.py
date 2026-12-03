"""Stable service-local paper numbers and safe, readable PDF download names."""
import re
import unicodedata

from .models import PaperNumber
from .archive import ArchiveError


def paper_number(paper_id):
    number = PaperNumber.objects.filter(paper_id=paper_id).values_list('number', flat=True).first()
    if number is None:
        row, _ = PaperNumber.objects.get_or_create(paper_id=paper_id)
        number = row.number
    return number


def pdf_filename(number, title):
    # ASCII names behave consistently in browser downloads and Content-Disposition.
    ascii_title = unicodedata.normalize('NFKD', str(title)).encode('ascii', 'ignore').decode()
    slug = re.sub(r'[^a-z0-9]+', '-', ascii_title.lower()).strip('-')[:64].rstrip('-')
    return f'paper_{number}' + (f'_{slug}' if slug else '') + '.pdf'


def manuscript_filename(paper_id, state, artifact, requested=None):
    number = paper_number(paper_id)
    if requested is not None:
        if not re.fullmatch(r'paper_' + str(number) + r'(?:_[a-z0-9-]{1,64})?\.pdf', requested):
            raise ArchiveError('Choose a PDF download name for this paper number.')
        return requested
    source = artifact.get('source') or {}
    return pdf_filename(number, source.get('title') or state.get('title', ''))
