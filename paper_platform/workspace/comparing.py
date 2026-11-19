"""Read-only comparisons of two retained paper revisions, independent of ancestry."""
import difflib
import json
import os
import re
import subprocess
import tempfile
from .archive import ArchiveError

PREVIEW_LIMIT = 256 * 1024
FILES = {'workspace.json', 'manuscript.md', 'manuscript.tex'}


def clipped(text):
    return {'text': text[:PREVIEW_LIMIT], 'truncated': len(text) > PREVIEW_LIMIT}


def compare_records(archive, records, before, after):
    # IDs come exclusively from validated common records, never Git expressions
    # supplied by callers. The private Git repository is a rebuildable index.
    refs = [r['git_commit'] for r in (before, after)]
    if any(not re.fullmatch(r'[a-f0-9]{40}', ref) for ref in refs):
        raise ArchiveError('Invalid retained Git commit')
    repo = archive.private / f'{archive.paper_id}.git'
    env = {'PATH': os.defpath, 'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
    command = ['git', '--git-dir', str(repo)]

    def git(*args):
        # File-backed stdout bounds application memory, including a large raw
        # workspace line. The UI explicitly marks shortened previews.
        try:
            with tempfile.TemporaryFile() as output:
                subprocess.run(command + list(args), stdout=output, stderr=subprocess.PIPE,
                               stdin=subprocess.DEVNULL, env=env, check=True, timeout=10)
                output.seek(0)
                data = output.read(PREVIEW_LIMIT + 1)
                return {'text': data[:PREVIEW_LIMIT].decode('utf-8', errors='replace'), 'truncated': len(data) > PREVIEW_LIMIT}
        except (subprocess.SubprocessError, OSError) as error:
            raise ArchiveError('Git comparison could not be read. Retry or rebuild the paper Git index.') from error

    with archive.lock():
        try:
            for ref in refs:
                git('cat-file', '-e', ref + '^{commit}')
        except ArchiveError:
            archive.rebuild_git(records)
        options = ['diff', '--no-ext-diff', '--no-textconv', '--no-color', '--no-renames']
        names = git(*options, '--name-status', *refs, '--')['text']
        files = []
        for line in names.splitlines():
            status, path = line.split('\t', 1)
            if path not in FILES:
                raise ArchiveError('Unexpected file in paper Git index')
            patch = git(*options, '--src-prefix=a/', '--dst-prefix=b/', '--unified=3', *refs, '--', path)
            if path == 'workspace.json':
                # Same complete snapshots as the Git blobs, with stable indentation
                # so title/comments/experiments can be inspected line by line.
                formatted = [json.dumps(r['state'], sort_keys=True, ensure_ascii=False, indent=2).splitlines(keepends=True) for r in (before, after)]
                chunks, length = [], 0
                for chunk in difflib.unified_diff(*formatted, fromfile='a/workspace.json', tofile='b/workspace.json'):
                    chunks.append(chunk)
                    length += len(chunk)
                    if length > PREVIEW_LIMIT:
                        break
                display = clipped(''.join(chunks))
            else:
                display = patch
            files.append({'path': path, 'status': status, 'patch': display, 'formatted': path == 'workspace.json'})
        raw = git(*options, '--src-prefix=a/', '--dst-prefix=b/', '--unified=3', *refs, '--')

    def summary(record):
        return {k: record[k] for k in ('id', 'git_commit', 'branch', 'sequence', 'note', 'actor', 'created_at')}

    def manuscript(record):
        artifact = record['state'].get('manuscript')
        return {k: artifact[k] for k in ('sha256', 'name')} if artifact else None

    pdfs = {'from': manuscript(before), 'to': manuscript(after)}
    return {'from': summary(before), 'to': summary(after), 'files': files, 'raw_patch': raw,
            'pdfs': pdfs, 'pdf_changed': (pdfs['from'] or {}).get('sha256') != (pdfs['to'] or {}).get('sha256')}
