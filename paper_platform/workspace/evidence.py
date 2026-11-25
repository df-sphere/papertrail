"""Versioned chart evidence. Uploaded scripts are retained files, never executed."""
import base64
import copy
import io
import re
import warnings
from PIL import Image, UnidentifiedImageError
from .archive import ArchiveError, Conflict, branch_name, canonical, fingerprint, immutable_write, text_value, uid

MAX_FILE = 4 * 1024 * 1024
MAX_UPLOAD = 8 * 1024 * 1024
MAX_FILES = 40
FIGURE_TYPES = ('image/png', 'image/jpeg', 'application/pdf')


def filename(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}', value):
        raise ArchiveError('Use a filename with letters, numbers, dots, dashes or underscores, without folders')
    return value


def digest(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise ArchiveError('Invalid evidence file fingerprint')
    return value


def optional_text(value, limit=10000):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ArchiveError(f'Expected text of at most {limit} characters')
    return value


def collection(value, limit, label):
    if not isinstance(value, list) or len(value) > limit or any(not isinstance(item, dict) for item in value):
        raise ArchiveError(f'Expected at most {limit} {label}')
    return value


def asset_reference(value, artifacts, figure=False):
    if not isinstance(value, dict):
        raise ArchiveError('Attach a figure file' if figure else 'Attach a reproduction file')
    key = digest(value.get('sha256'))
    artifact = artifacts.get(key)
    if not artifact or artifact.get('kind') != 'experiment-file':
        raise ArchiveError('Evidence file is not available in this revision or upload')
    if figure and artifact.get('media_type') not in FIGURE_TYPES:
        raise ArchiveError('Charts must be PNG, JPEG or PDF files')
    return {'sha256': key, 'name': filename(value.get('name')),
            'media_type': artifact['media_type'], 'size': artifact['size']}


def clean_evidence(value, artifacts):
    if not isinstance(value, dict):
        raise ArchiveError('Expected structured experiment evidence')
    reproductions = value.get('reproductions', {})
    if not isinstance(reproductions, dict) or len(reproductions) > 20:
        raise ArchiveError('Expected at most 20 reproduction recipes')
    clean_reproductions = {}
    for key, item in reproductions.items():
        if uid(key) != key or not isinstance(item, dict):
            raise ArchiveError('Invalid reproduction identity')
        files, names = [], set()
        for attached in collection(item.get('files', []), 20, 'reproduction files'):
            file = asset_reference(attached, artifacts)
            role = attached.get('role')
            if role not in ('script', 'input'):
                raise ArchiveError('Reproduction files must be scripts or inputs')
            if file['name'] in names:
                raise ArchiveError('Reproduction filenames must be unique within a set')
            names.add(file['name'])
            files.append({**file, 'role': role})
        references = []
        for reference in collection(item.get('references', []), 10, 'external input references'):
            references.append({'location': text_value(reference.get('location'), 2000),
                               'sha256': digest(reference.get('sha256')),
                               'description': text_value(reference.get('description'), 1000)})
        if not any(file['role'] == 'script' for file in files):
            raise ArchiveError('Each reproduction recipe needs the script that created its outputs')
        if not any(file['role'] == 'input' for file in files) and not references:
            raise ArchiveError('Attach reproduction inputs or provide an external input reference and SHA-256 checksum')
        clean_reproductions[key] = {
            'title': text_value(item.get('title'), 160),
            'command': text_value(item.get('command'), 2000),
            'environment': text_value(item.get('environment'), 3000),
            'parameters': optional_text(item.get('parameters', ''), 3000),
            'files': files, 'references': references,
        }
    sections, section_ids, chart_ids, chart_count = [], set(), set(), 0
    table_ids = set()
    for section in collection(value.get('subsections', []), 30, 'subsections'):
        section_id = uid(section.get('id'))
        if section_id in section_ids:
            raise ArchiveError('Subsection identifiers must be unique')
        section_ids.add(section_id)
        charts = []
        for chart in collection(section.get('charts', []), 20, 'charts per subsection'):
            chart_id = uid(chart.get('id'))
            if chart_id in chart_ids:
                raise ArchiveError('Chart identifiers must be unique in an experiment')
            chart_ids.add(chart_id)
            chart_count += 1
            if chart_count > 40:
                raise ArchiveError('An experiment can contain at most 40 charts')
            reproduction = chart.get('reproduction_id')
            if not isinstance(reproduction, str) or reproduction not in clean_reproductions:
                raise ArchiveError('Each chart must reference a reproduction recipe with its script and inputs')
            charts.append({'id': chart_id, 'title': text_value(chart.get('title'), 240),
                           'explanation': optional_text(chart.get('explanation', '')),
                           'figure': asset_reference(chart.get('figure'), artifacts, figure=True),
                           'reproduction_id': reproduction})
        cleaned = {'id': section_id, 'title': text_value(section.get('title'), 160),
                   'explanation': optional_text(section.get('explanation', '')), 'charts': charts}
        if 'tables' in section:
            from .tables import clean_table
            cleaned['tables'] = []
            for table in collection(section['tables'], 10, 'tables per subsection'):
                table = clean_table(table, clean_reproductions)
                if table['id'] in table_ids or table['id'] in chart_ids:
                    raise ArchiveError('Table identifiers must be unique in an experiment')
                table_ids.add(table['id'])
                if len(table_ids) > 20:
                    raise ArchiveError('An experiment can contain at most 20 tables')
                cleaned['tables'].append(table)
        sections.append(cleaned)
    if table_ids & chart_ids:
        raise ArchiveError('Tables and charts must have distinct identifiers')
    result = {'subsections': sections, 'reproductions': clean_reproductions}
    if len(referenced_files(result)) > MAX_FILES:
        raise ArchiveError('An experiment can reference at most 40 distinct evidence files')
    if len(canonical(result)) > 400000:
        raise ArchiveError('Experiment evidence text is too large (400 KB maximum)')
    return result


def referenced_files(evidence):
    return {chart['figure']['sha256'] for section in evidence['subsections'] for chart in section['charts']} | {
        file['sha256'] for reproduction in evidence['reproductions'].values() for file in reproduction['files']}


def media_type(data):
    if data.startswith(b'%PDF-'):
        if b'%%EOF' not in data[-2048:]:
            raise ArchiveError('Invalid chart PDF trailer')
        return 'application/pdf'
    if data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8'):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as image:
                    if image.format not in ('PNG', 'JPEG') or image.width * image.height > 16000000:
                        raise ArchiveError('Chart images must be PNG/JPEG with at most 16 million pixels')
                    image.verify()
                    return 'image/png' if image.format == 'PNG' else 'image/jpeg'
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombWarning, Image.DecompressionBombError) as error:
            raise ArchiveError('Invalid or oversized chart image') from error
    return 'application/octet-stream'


def decode_uploads(uploads):
    result, total = {}, 0
    for upload in collection(uploads, MAX_FILES, 'uploaded evidence files'):
        key = digest(upload.get('sha256'))
        encoded = upload.get('content_base64')
        if not isinstance(encoded, str) or len(encoded) > ((MAX_FILE + 2) // 3) * 4:
            raise ArchiveError('Each evidence file must be at most 4 MB')
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as error:
            raise ArchiveError('Invalid evidence file encoding') from error
        total += len(data)
        if not data or len(data) > MAX_FILE or total > MAX_UPLOAD:
            raise ArchiveError('Evidence uploads must be nonempty, at most 4 MB each and 8 MB per save')
        if fingerprint(data) != key or key in result:
            raise ArchiveError('Evidence file checksum mismatch or duplicate upload')
        result[key] = (data, {'sha256': key, 'size': len(data), 'name': key,
                              'media_type': media_type(data), 'kind': 'experiment-file'})
    return result


def commit_experiment(archive, branch, expected, actor, note, request_id, experiment, uploads):
    """Validate a full edit, then publish one commit under the ordinary paper lock."""
    from .sections import apply_experiment, experiment_numbers
    branch = branch_name(branch)
    if not isinstance(experiment, dict):
        raise ArchiveError('Expected a structured experiment')
    decoded = decode_uploads(uploads)
    command = {'type': 'experiment_evidence', 'experiment': experiment,
               'uploads': sorted(decoded)}
    with archive.lock():
        records = archive.records()
        retried = archive.retry(records, request_id, actor, note, command, branch)
        if retried:
            return retried
        parent = archive.head(branch, records)
        latest = parent
        from .branch_policy import require_working_creator, require_compatible_head
        require_working_creator(records, branch, actor)
        from .conflicts import submission_base
        parent, review_needed = submission_base(archive, records, parent, expected, actor, note, request_id, command)
        state = copy.deepcopy(parent['state'])
        for key, (_, metadata) in decoded.items():
            existing = state['artifacts'].get(key)
            if existing and existing != metadata:
                raise ArchiveError('This file is already retained as a different artifact type')
            state['artifacts'][key] = metadata
        numbers = experiment_numbers(records)
        item_id = uid(experiment['id']) if experiment.get('id') else None
        number = numbers.get(item_id, max(numbers.values(), default=0) + 1)
        before = set(state['experiments'])
        apply_experiment(state, experiment, actor, number)
        item_id = item_id or next(iter(set(state['experiments']) - before))
        evidence = state['experiments'][item_id].get('evidence', {'subsections': [], 'reproductions': {}})
        if set(decoded) - referenced_files(evidence):
            raise ArchiveError('Uploaded files must be attached to this experiment')
        if state == parent['state']:
            raise ArchiveError('No experiment changes to commit')
        # All metadata validation precedes publication. A failed append can leave
        # unreferenced blobs; they are inaccessible and excluded from exports.
        for key, (data, _) in decoded.items():
            immutable_write(archive.path / 'artifacts' / key, data)
        if review_needed:
            from .conflicts import retain
            retain(archive, records, latest, parent, state, actor, note, request_id, command)
        return archive.append(records, branch, [parent['id']], state, actor, note, request_id, command)
