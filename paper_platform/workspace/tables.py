"""Small, literal table data. CSV imports are retained; no expressions execute."""
import csv
import io
from .archive import ArchiveError, text_value, uid

MAX_ROWS = 200
MAX_COLUMNS = 20
MAX_CSV = 128000


def literal(value, limit=2000):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ArchiveError(f'Table cells must be text of at most {limit} characters')
    return value


def table_data(columns, rows):
    if not isinstance(columns, list) or not 1 <= len(columns) <= MAX_COLUMNS:
        raise ArchiveError('A table needs 1–20 columns')
    clean = []
    for column in columns:
        if not isinstance(column, dict):
            raise ArchiveError('Each table column needs a name and optional unit')
        clean.append({'name': text_value(column.get('name'), 120), 'unit': literal(column.get('unit', ''), 80)})
    if len({column['name'] for column in clean}) != len(clean):
        raise ArchiveError('Table column names must be distinct')
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ArchiveError('A table needs 1–200 data rows')
    values = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(clean):
            raise ArchiveError('Every table row must match the number of columns')
        values.append([literal(cell) for cell in row])
    return clean, values


def parse_csv(value):
    literal(value, MAX_CSV)
    if len(value.encode('utf-8')) > MAX_CSV:
        raise ArchiveError('Table CSV imports are limited to 128 KB')
    try:
        rows = list(csv.reader(io.StringIO(value.lstrip('\ufeff'), newline=''), strict=True))
    except csv.Error as error:
        raise ArchiveError('Invalid CSV quoting') from error
    if len(rows) < 2:
        raise ArchiveError('CSV needs a header and at least one data row')
    return table_data([{'name': cell} for cell in rows[0]], rows[1:])


def clean_table(value, reproductions):
    from .evidence import filename
    columns, rows = table_data(value.get('columns'), value.get('rows'))
    recipe = value.get('reproduction_id', '')
    if not isinstance(recipe, str) or (recipe and recipe not in reproductions):
        raise ArchiveError('Table refers to a missing reproduction recipe')
    source = value.get('source')
    if source is not None:
        if not isinstance(source, dict) or source.get('kind') not in ('imported', 'generated'):
            raise ArchiveError('Invalid table import source')
        parse_csv(source.get('csv'))
        if source['kind'] == 'generated' and not recipe:
            raise ArchiveError('Generated tables need a reproduction recipe')
        source = {'name': filename(source.get('name')), 'csv': source['csv'], 'kind': source['kind']}
    return {'id': uid(value.get('id')), 'title': text_value(value.get('title'), 240),
            'explanation': literal(value.get('explanation', ''), 10000),
            'columns': columns, 'rows': rows, 'source': source, 'reproduction_id': recipe}
