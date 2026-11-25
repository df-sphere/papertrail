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
MAX_RETAINED_TABS = 400


def active_tabs(state):
    return {key: tab for key, tab in state.get('tabs', {}).items() if not tab.get('removed')}


def prepare_section_command(state, command, commit_id):
    """Bind a manually selected PDF page to the manuscript actually being edited."""
    if command.get('type') != 'tab' or 'paper_link' not in command or command['paper_link'] is None:
        return command
    link = command['paper_link']
    if not isinstance(link, dict) or set(link) != {'page'}:
        raise ArchiveError('Choose a paper page; its manuscript version is assigned by the server.')
    page = link['page']
    if type(page) is not int or not 1 <= page <= 10000:
        raise ArchiveError('Paper page must be a whole number between 1 and 10000.')
    manuscript = state.get('manuscript')
    if not manuscript:
        raise ArchiveError('Attach a manuscript before linking a section to a paper page.')
    return {**command, 'paper_link': {'page': page, 'manuscript_sha256': manuscript['sha256'], 'commit_id': commit_id}}


def validate_paper_link(state, link):
    if link is None:
        return
    if not isinstance(link, dict) or set(link) != {'page', 'manuscript_sha256', 'commit_id'}:
        raise ArchiveError('Invalid section paper link.')
    if type(link['page']) is not int or not 1 <= link['page'] <= 10000:
        raise ArchiveError('Invalid section paper page.')
    for key in ('manuscript_sha256', 'commit_id'):
        if not isinstance(link[key], str) or not re.fullmatch('[a-f0-9]{64}', link[key]):
            raise ArchiveError('Invalid section paper version.')
    artifact = state['artifacts'].get(link['manuscript_sha256'])
    if not artifact or artifact.get('media_type') != 'application/pdf':
        raise ArchiveError('Section paper link must refer to a retained manuscript PDF.')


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
    active = active_tabs(state)
    if command['type'] == 'tab_order':
        ids = command.get('ids')
        if (not isinstance(ids, list) or any(not isinstance(i, str) for i in ids)
                or len(ids) != len(active) or len(set(ids)) != len(ids) or set(ids) != set(active)):
            raise ArchiveError('Section order must contain every active section exactly once')
        for position, tab_id in enumerate(ids):
            tabs[tab_id]['position'] = position
        return
    tab_id = uid(command['id']) if command.get('id') else str(uuid4())
    old = tabs.get(tab_id)
    if command.get('id') and not old:
        raise ArchiveError('Tab does not exist in this revision')
    if old and old.get('removed'):
        raise ArchiveError('This section was removed. Its experiments and discussion remain available.')
    if command['type'] in ('tab_remove', 'tab_experiments'):
        if not old:
            raise ArchiveError('Choose an existing section.')
        if command['type'] == 'tab_remove':
            # Retain identity and links for comments/history and concurrent edits.
            # Removed sections are excluded from active navigation/group membership.
            tabs[tab_id] = {**old, 'removed': True}
            return
        ids = command.get('experiment_ids')
        experiments = {key:item for key,item in state['experiments'].items() if not item.get('deleted')}
        if (not isinstance(ids, list) or any(not isinstance(i, str) for i in ids)
                or len(ids) != len(set(ids)) or any(i not in experiments for i in ids)):
            raise ArchiveError('Choose distinct existing experiments for this section.')
        for item_id, item in experiments.items():
            links = [key for key in item.get('tab_ids', []) if key in active and key != tab_id]
            if item_id in ids: links.append(tab_id)
            if (item_id in ids) != (tab_id in item.get('tab_ids', [])):
                item['tab_ids'] = links
        return
    if not old and len(active) >= MAX_TABS:
        raise ArchiveError(f'A paper can have at most {MAX_TABS} active experiment sections')
    if not old and len(tabs) >= MAX_RETAINED_TABS:
        raise ArchiveError(f'A paper can retain at most {MAX_RETAINED_TABS} experiment sections')
    link = command.get('paper_link', old.get('paper_link') if old else None)
    validate_paper_link(state, link)
    tabs[tab_id] = {
        **(old or {}),
        'id': tab_id, 'title': text_value(command.get('title'), 80),
        'description': optional_text(command.get('description', old.get('description', '') if old else ''), 10000),
        'position': old['position'] if old else max((t['position'] for t in active.values()), default=-1) + 1,
        'actor': old['actor'] if old else actor,
    }
    if 'paper_link' in command:
        tabs[tab_id]['paper_link'] = link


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
        if 'tab_ids' in command and state['tabs'][tab_id].get('removed'):
            raise ArchiveError('Choose active sections when updating experiment links.')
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
    if not isinstance(tabs, dict) or len(tabs) > MAX_RETAINED_TABS or len(active_tabs(state)) > MAX_TABS:
        raise ArchiveError('Invalid section tabs')
    for tab_id, tab in tabs.items():
        if uid(tab_id) != tab.get('id'):
            raise ArchiveError('Invalid tab identity')
        text_value(tab.get('title'), 80)
        optional_text(tab.get('description', ''), 10000)
        if type(tab.get('position')) is not int or tab['position'] < 0:
            raise ArchiveError('Invalid tab position')
        if 'removed' in tab and type(tab['removed']) is not bool:
            raise ArchiveError('Invalid section removal state')
        validate_paper_link(state, tab.get('paper_link'))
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
