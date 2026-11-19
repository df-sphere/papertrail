"""Bounded page-only adapter for Tectonic 0.17 SyncTeX version 1 output.

Only source line / output sheet associations are consumed, not coordinates or
arbitrary referenced files. Unsupported/missing maps leave manual navigation.
"""
import gzip
import re
import zlib

MAP_LIMIT = 4 * 1024 * 1024


def source_pages(text, body, prefix_lines=1):
    if not text.startswith('SyncTeX Version:1\n') or 'Content:\n' not in text or 'Postamble:' not in text:
        return []
    tags = {int(tag) for tag, name in re.findall(r'^Input:(\d{1,6}):(.+)$', text, re.M)
            if name in ('manuscript.tex', './manuscript.tex', '/work/manuscript.tex', '/work/./manuscript.tex')}
    lines = body.split('\n')
    pages, page, content = {}, 0, False
    for record in text.splitlines():
        if record == 'Content:':
            content = True
        elif record.startswith('Postamble:'):
            break
        elif content and re.fullmatch(r'\{\d{1,6}', record):
            page = int(record[1:])
        elif content and record.startswith('}'):
            page = 0
        elif content and page:
            # Horizontal boxes/boundaries and content nodes carry file-tag,line.
            # Ignore page-wide vertical boxes, which often refer to end-document.
            match = re.match(r'[(hkrgx$c](\d{1,6}),(\d{1,6})(?:,-?\d{1,6})?:', record)
            if not match or int(match[1]) not in tags:
                continue
            line = int(match[2]) - prefix_lines
            if not 1 <= line <= len(lines) or not 1 <= page <= 10000:
                continue
            if re.fullmatch(r'\s*\\(?:begin\{document\}|end\{document\}|newpage|clearpage)\s*(?:%.*)?', lines[line - 1]):
                continue
            # A source line spanning pages targets its first rendered occurrence.
            pages.setdefault(line, page)
    return [{'line': line, 'page': pages[line]} for line in sorted(pages)]


def read_source_pages(work, body, prefix_lines):
    for name in ('manuscript.synctex.gz', 'manuscript.synctex'):
        path = work / name
        if path.is_symlink() or not path.is_file():
            continue
        try:
            opener = gzip.open if name.endswith('.gz') else open
            with opener(path, 'rb') as stream:
                data = stream.read(MAP_LIMIT + 1)
            if len(data) > MAP_LIMIT:
                return []
            return source_pages(data.decode('utf-8', errors='replace'), body, prefix_lines)
        except (OSError, EOFError, zlib.error):
            return []
    return []
