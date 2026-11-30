"""Validated manuscript locations; content identity always comes from the server."""
import math

from .archive import ArchiveError

INPUT_FIELDS = {'kind', 'page', 'rects', 'quote', 'prefix', 'suffix'}


def location(value, record):
    manuscript = record['state'].get('manuscript')
    if not manuscript:
        raise ArchiveError('Attach a manuscript before selecting a comment location.')
    if not isinstance(value, dict) or set(value) - INPUT_FIELDS:
        raise ArchiveError('Provide only the documented comment location fields.')
    kind, page, rects = value.get('kind'), value.get('page'), value.get('rects')
    if kind not in ('text', 'area') or type(page) is not int or not 1 <= page <= 10000:
        raise ArchiveError('Choose a text or area location and a valid one-based PDF page.')
    if not isinstance(rects, list) or not 1 <= len(rects) <= 100 or kind == 'area' and len(rects) != 1:
        raise ArchiveError('Choose one area or up to 100 text highlight rectangles on one page.')
    clean = []
    for rect in rects:
        if not isinstance(rect, dict) or set(rect) != {'x', 'y', 'width', 'height'}:
            raise ArchiveError('Invalid highlight rectangle.')
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in rect.values()):
            raise ArchiveError('Highlight coordinates must be finite numbers.')
        x, y, width, height = (rect[key] for key in ('x', 'y', 'width', 'height'))
        if not (0 <= x < 1 and 0 <= y < 1 and 0 < width <= 1 and 0 < height <= 1 and x + width <= 1.000001 and y + height <= 1.000001):
            raise ArchiveError('Highlight coordinates must stay within the PDF page, normalized from 0 to 1.')
        clean.append(dict(rect))
    texts = {}
    for key, limit in (('quote', 10000), ('prefix', 200), ('suffix', 200)):
        text = value.get(key, '')
        if not isinstance(text, str) or len(text) > limit or '\x00' in text:
            raise ArchiveError(f'Invalid {key} in the comment location.')
        texts[key] = text
    if kind == 'text' and not texts['quote'].strip():
        raise ArchiveError('A text highlight must retain its selected passage.')
    if kind == 'area' and any(texts.values()):
        raise ArchiveError('An area location cannot claim a text selection.')
    return {'kind': kind, 'page': page, 'rects': clean, **texts,
            'commit_id': record['id'], 'paper_version': manuscript['sha256']}


def validate_retained(value, records):
    if not isinstance(value, dict) or set(value) != INPUT_FIELDS | {'commit_id', 'paper_version'}:
        raise ArchiveError('Invalid retained comment location.')
    record = records[value['commit_id']]
    if location({key: value[key] for key in INPUT_FIELDS}, record) != value:
        raise ArchiveError('Comment location does not match its retained manuscript.')


def for_revision(thread, record, reachable):
    """Select only attachments made in this revision's ancestry; never alter origin."""
    original = thread.get('anchor')
    if not original:
        return None
    candidates = [original, *(row['location'] for row in thread.get('anchor_updates', [])
                              if row['location']['commit_id'] in reachable)]
    digest = (record['state'].get('manuscript') or {}).get('sha256')
    return next((value for value in reversed(candidates) if value['paper_version'] == digest), candidates[-1])
