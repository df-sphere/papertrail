"""Versioned section tabs and small published experiment records.

These values belong to the workspace snapshot, never private database indexes.
Scripts are retained text for inspection; accepting them does not execute them.
"""
import math
import re
from uuid import uuid4
from .archive import ArchiveError, text_value, uid

BUILTIN_TABS = ('experiments', 'pending', 'history')
MAX_TABS = 40


def optional_text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ArchiveError(f'Text must contain at most {limit} characters')
    return value


def tab_target(state, value):
    if value in BUILTIN_TABS:
        return value
    tab_id = uid(value)
    if tab_id not in state.get('tabs', {}):
        raise ArchiveError('Tab does not exist in this revision')
    return tab_id


def apply_tab(state, command, actor):
    tabs = state.setdefault('tabs', {})
    if command['type'] == 'tab_order':
        ids = command.get('ids')
        if (not isinstance(ids, list) or any(not isinstance(i, str) for i in ids)
                or len(ids) != len(tabs) or len(set(ids)) != len(ids) or set(ids) != set(tabs)):
            raise ArchiveError('Tab order must contain every current section tab exactly once')
        for position, tab_id in enumerate(ids):
            tabs[tab_id]['position'] = position
        return
    tab_id = uid(command['id']) if command.get('id') else str(uuid4())
    old = tabs.get(tab_id)
    if command.get('id') and not old:
        raise ArchiveError('Tab does not exist in this revision')
    if not old and len(tabs) >= MAX_TABS:
        raise ArchiveError(f'A paper can have at most {MAX_TABS} section tabs')
    tabs[tab_id] = {
        'id': tab_id, 'title': text_value(command.get('title'), 80),
        'description': optional_text(command.get('description', old.get('description', '') if old else ''), 10000),
        'position': old['position'] if old else max((t['position'] for t in tabs.values()), default=-1) + 1,
        'actor': old['actor'] if old else actor,
    }


def clean_metrics(metrics):
    if not isinstance(metrics, list) or len(metrics) > 100:
        raise ArchiveError('Expected at most 100 metrics')
    clean = []
    for metric in metrics:
        if not isinstance(metric, dict):
            raise ArchiveError('Each metric must be an object')
        value = metric.get('value')
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise ArchiveError('Metric must be a finite number or null')
        clean.append({**{k: text_value(metric.get(k), 240) for k in ('name', 'unit', 'reference', 'group', 'aggregation', 'run_id')}, 'value': value})
    return clean


def clean_scripts(scripts):
    if not isinstance(scripts, list) or len(scripts) > 10:
        raise ArchiveError('Expected at most 10 supporting scripts')
    names, clean, size = set(), [], 0
    for script in scripts:
        if not isinstance(script, dict):
            raise ArchiveError('Each script needs a filename and text content')
        name = script.get('name')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}', name):
            raise ArchiveError('Use a simple script filename without folders')
        if name in names:
            raise ArchiveError('Supporting script filenames must be unique')
        content = optional_text(script.get('content'), 100000)
        if not content.strip():
            raise ArchiveError('Supporting scripts cannot be empty')
        size += len(content.encode('utf-8'))
        if size > 200000:
            raise ArchiveError('Supporting scripts must total at most 200 KB')
        names.add(name)
        clean.append({'name': name, 'content': content})
    return clean


def experiment_numbers(records):
    """Allocate under the paper lock, including other branches and tombstones.

Legacy experiments get deterministic numbers for future edits without changing
their retained bytes. New experiments on independent branches never share a number.
"""
    numbers = {}
    for record in records:
        for item_id, item in record['state']['experiments'].items():
            if item_id not in numbers:
                numbers[item_id] = item.get('number', max(numbers.values(), default=0) + 1)
    return numbers


def apply_experiment(state, command, actor, number):
    item_id = uid(command['id']) if command.get('id') else str(uuid4())
    old = state['experiments'].get(item_id, {})
    if command.get('id') and (not old or old.get('deleted')):
        raise ArchiveError('Experiment does not exist in this revision')
    links = command.get('tab_ids', old.get('tab_ids', []))
    if not isinstance(links, list) or len(links) > MAX_TABS or any(not isinstance(i, str) for i in links) or len(set(links)) != len(links):
        raise ArchiveError('Choose distinct section tabs for the experiment')
    for tab_id in links:
        if uid(tab_id) not in state.get('tabs', {}):
            raise ArchiveError('Experiment refers to a missing section tab')
    state['experiments'][item_id] = {
        **old, 'id': item_id, 'number': old.get('number', number),
        'title': text_value(command.get('title', old.get('title')), 240),
        'question': text_value(command.get('question', old.get('question')), 3000),
        'summary': optional_text(command.get('summary', old.get('summary', '')), 10000),
        'conclusions': optional_text(command.get('conclusions', old.get('conclusions', '')), 10000),
        'metrics': clean_metrics(command.get('metrics', old.get('metrics', []))),
        'scripts': clean_scripts(command.get('scripts', old.get('scripts', []))),
        'tab_ids': links, 'status': old.get('status', 'unverified'),
        'actor': old.get('actor', actor),
    }
    if 'evidence' in command or 'evidence' in old:
        from .evidence import clean_evidence
        state['experiments'][item_id]['evidence'] = clean_evidence(command.get('evidence', old.get('evidence')), state['artifacts'])


def validate_sections(state):
    tabs = state.get('tabs', {})
    if not isinstance(tabs, dict) or len(tabs) > MAX_TABS:
        raise ArchiveError('Invalid section tabs')
    for tab_id, tab in tabs.items():
        if uid(tab_id) != tab.get('id'):
            raise ArchiveError('Invalid tab identity')
        text_value(tab.get('title'), 80)
        optional_text(tab.get('description', ''), 10000)
        if type(tab.get('position')) is not int or tab['position'] < 0:
            raise ArchiveError('Invalid tab position')
    for item in state['experiments'].values():
        for tab_id in item.get('tab_ids', []):
            if tab_id not in tabs:
                raise ArchiveError('Experiment refers to a missing section tab')
        optional_text(item.get('summary', ''), 10000)
        optional_text(item.get('conclusions', ''), 10000)
        clean_scripts(item.get('scripts', []))
        clean_metrics(item['metrics'])
        if 'evidence' in item:
            from .evidence import clean_evidence
            if clean_evidence(item['evidence'], state['artifacts']) != item['evidence']:
                raise ArchiveError('Invalid experiment evidence metadata')
    for thread in state['threads'].values():
        if thread['target']['kind'] == 'tab':
            tab_target(state, thread['target']['id'])
