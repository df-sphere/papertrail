"""Draft preview and one-record manuscript publication."""
import copy
import io
import re
from functools import partial
from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from .archive import ArchiveError, Conflict, ancestors, branch_heads, branch_name, canonical, fingerprint, immutable_write, text_value
from .latex import compile_latex


FONT = 'Times-Roman'
for folder in (Path('/usr/share/fonts/dejavu-serif-fonts'), Path('/usr/share/fonts/truetype/dejavu')):
    if (folder / 'DejaVuSerif.ttf').is_file():
        for suffix, file_suffix in (('', ''), ('-Bold', '-Bold'), ('-Italic', '-Italic'), ('-BoldItalic', '-BoldItalic')):
            pdfmetrics.registerFont(TTFont('PaperSerif' + suffix, str(folder / ('DejaVuSerif' + file_suffix + '.ttf'))))
        pdfmetrics.registerFontFamily('PaperSerif', normal='PaperSerif', bold='PaperSerif-Bold', italic='PaperSerif-Italic', boldItalic='PaperSerif-BoldItalic')
        FONT = 'PaperSerif'
        break


def document(value):
    if not isinstance(value, dict) or value.get('format', 'markdown') not in ('markdown', 'latex'):
        raise ArchiveError('Expected a Markdown or LaTeX manuscript')
    title = text_value(value.get('title'), 240)
    text_value(value.get('body'), 100000)
    # Preserve source lines exactly for source-to-PDF navigation and Git history.
    body = value['body'].replace('\r\n', '\n').replace('\r', '\n')
    if any(ord(c) < 32 and c not in '\n\t' for c in title + body):
        raise ArchiveError('Manuscript contains unsupported control characters')
    if body.count('\n') > 2000:
        raise ArchiveError('Use at most 2000 lines in this editor')
    return {'format': value.get('format', 'markdown'), 'title': title, 'body': body}


def render_pdf(source, synthetic=False):
    """Small Markdown subset: headings, paragraphs, bullets, bold and italics.

    Escape every user byte before introducing our own Paragraph markup. Uploaded
    HTML, images, URLs and TeX are never interpreted or fetched.
    """
    source = document(source)
    if source['format'] == 'latex':
        return compile_latex(source['title'], source['body'])[0]
    def inline(value):
        value = escape(value)
        value = re.sub(r'\*\*([^*\n]+)\*\*', r'<b>\1</b>', value)
        return re.sub(r'(?<!\*)\*([^*\n]+)\*(?!\*)', r'<i>\1</i>', value)
    regular = ParagraphStyle('body', fontName=FONT, fontSize=11, leading=17, spaceAfter=10)
    heading = ParagraphStyle('heading', parent=regular, fontSize=15, leading=21, spaceBefore=12, spaceAfter=8, keepWithNext=True)
    title = ParagraphStyle('title', parent=regular, fontSize=23, leading=30, spaceAfter=20)
    story = []
    if synthetic:
        story.append(Paragraph('SYNTHETIC DEMONSTRATION — NOT RESEARCH EVIDENCE', ParagraphStyle('notice', parent=regular, fontSize=8, textColor=colors.HexColor('#4c6b67'))))
    story.append(Paragraph(escape(source['title']), title))
    paragraph = []
    def flush():
        if paragraph:
            story.append(Paragraph(inline(' '.join(paragraph)), regular))
            paragraph.clear()
    for line in source['body'].splitlines():
        line = line.strip()
        match = re.match(r'^#{1,3}\s+(.+)', line)
        if not line:
            flush()
        elif match:
            flush(); story.append(Paragraph(inline(match[1]), heading))
        elif line.startswith(('- ', '* ')):
            flush(); story.append(Paragraph(inline(line[2:]), regular, bulletText='•'))
        else:
            paragraph.append(line)
    flush()
    story.append(Spacer(1, 1))
    output = io.BytesIO()
    pdf = SimpleDocTemplate(output, pagesize=(612, 792), leftMargin=58, rightMargin=58, topMargin=54, bottomMargin=54, title=source['title'], author='Papertrail', pageCompression=1, invariant=1)
    def footer(canvas, doc):
        canvas.saveState(); canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#667878'))
        canvas.drawString(58, 30, 'Papertrail · manuscript revision')
        canvas.drawRightString(554, 30, str(doc.page)); canvas.restoreState()
    pdf.build(story, onFirstPage=footer, onLaterPages=footer, canvasmaker=partial(Canvas, invariant=1))
    result = output.getvalue()
    if len(result) > 12 * 1024 * 1024:
        raise ArchiveError('Rendered manuscript exceeds 12 MB')
    return result


def base_record(archive, records, branch, expected):
    head = archive.head(branch, records)
    if expected not in ancestors(records, head['id']):
        raise ArchiveError('The draft base is not in this branch history')
    record = next(r for r in records if r['id'] == expected)
    if record['branch'].startswith('review/'):
        raise ArchiveError('Start editing from an official paper revision')
    return head, record


def commit_edit(archive, branch, expected, new_branch, draft, description, actor, note, request_id):
    branch = branch_name(branch)
    target = branch_name(new_branch) if new_branch is not None else branch
    source = document(draft)
    if not isinstance(description, str) or len(description) > 3000:
        raise ArchiveError('Description must contain at most 3000 characters')
    from .branch_policy import can_write_master
    if target == 'master' and not can_write_master(actor):
        raise ArchiveError('Only root and root\'s authorized agents can commit to master')
    command = {'type': 'edit_paper', 'from_branch': branch, 'base_commit': expected, 'new_branch': new_branch, 'document': source, 'description': description}
    with archive.lock():
        records = archive.records()
        old = archive.retry(records, request_id, actor, note, command, target)
        if old:
            return old
        head, base = base_record(archive, records, branch, expected)
        review_needed = False
        if new_branch is not None:
            if target in branch_heads(records):
                raise Conflict('Branch name already exists; choose a new name')
            parent = base
        else:
            from .branch_policy import require_working_creator, require_compatible_head
            require_working_creator(records, branch, actor)
            from .conflicts import submission_base
            parent, review_needed = submission_base(archive, records, head, expected, actor, note, request_id, command)
        state = copy.deepcopy(parent['state'])
        if (state.get('manuscript') or {}).get('source') == source and state['title'] == source['title'] and state['description'] == description:
            raise ArchiveError('There are no paper changes to commit')
        data = render_pdf(source, state['synthetic'])
        digest = fingerprint(data)
        artifact = {'sha256': digest, 'size': len(data), 'name': 'paper.pdf', 'media_type': 'application/pdf', 'source': source, 'source_sha256': fingerprint(canonical(source)), 'renderer': 'papertext-v1'}
        if source['format'] == 'latex':
            artifact['renderer'] = 'latex-v1'
            artifact['build'] = {**compile_latex(source['title'], source['body'])[1], 'base_revision': base['id'], 'pdf_sha256': digest}
        immutable_write(archive.path / 'artifacts' / digest, data)
        state['title'], state['description'], state['manuscript'] = source['title'], description, artifact
        state['artifacts'][digest] = artifact
        if review_needed:
            from .conflicts import retain
            retain(archive, records, head, parent, state, actor, note, request_id, command)
        metadata = {'fork': {'base_commit': base['id'], 'from_branch': branch, 'source_head': head['id']}} if new_branch is not None else {}
        return archive.append(records, target, [parent['id']], state, actor, note, request_id, command, **metadata)


def pdf_upload(encoded, name='paper.pdf'):
    """JSON equivalent of the existing PDF upload, for agents and staging."""
    import base64
    from pathlib import Path
    if not isinstance(encoded, str) or len(encoded) > 16 * 1024 * 1024:
        raise ArchiveError('Provide a base64 PDF no larger than 12 MB.')
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        raise ArchiveError('Invalid PDF encoding.')
    if not data or len(data) > 12 * 1024 * 1024 or not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
        raise ArchiveError('Invalid PDF header, trailer or size.')
    from .archive import fingerprint, text_value
    return data, {'sha256': fingerprint(data), 'size': len(data),
                  'name': Path(text_value(name, 200)).name, 'media_type': 'application/pdf'}
