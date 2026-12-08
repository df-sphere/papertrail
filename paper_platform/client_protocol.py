"""Explicit worker contract and persistent service identity (no credentials saved)."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

WORKER_PROTOCOL = 1


def server_identity(api):
    capabilities = api.call('capabilities/')
    actor = capabilities.get('actor', {})
    if actor.get('kind') != 'agent' or not actor.get('id', '').startswith('agent:'):
        raise ValueError('Use an agent credential from Account & agents, not a human or task credential.')
    contract = capabilities.get('agent_worker')
    if contract is not None:
        if not isinstance(contract, dict) or WORKER_PROTOCOL not in contract.get('protocols', []):
            raise ValueError('The website does not support this worker protocol. Install a compatible client release.')
    else:
        # 0.28 shipped this same worker API before explicit protocol negotiation.
        version = api.call('schema/?mcp=1').get('version', '')
        if not re.fullmatch(r'0\.28\.[0-9]+', version):
            raise ValueError('This client requires Papertrail 0.28.x or a website advertising worker protocol 1.')
    url = urlsplit(api.url)
    host = url.hostname.lower()
    if ':' in host:
        host = '[' + host + ']'
    port = url.port
    suffix = f':{port}' if port and port != (443 if url.scheme == 'https' else 80) else ''
    return {'origin': f'{url.scheme.lower()}://{host}{suffix}', 'agent_id': actor['id']}


def state_directory(identity, provider, profile, root=None):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', profile):
        raise ValueError('--profile must be 1–64 letters, numbers, dots, underscores or hyphens.')
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:20]
    root = root or Path.home()/'.local'/'state'/'papertrail'/'clients'
    return Path(root)/digest/provider/profile


def bind_journal(journal, identity, provider, cwd, api=None):
    binding = {**identity, 'provider': provider, 'cwd': str(Path(cwd).resolve())}
    old = journal.state.get('binding')
    if old and old != binding:
        raise ValueError('This state directory belongs to another website, agent, provider or working directory. Use its original settings or a different --profile/--state-dir.')
    if not old and any(journal.state.get(key) for key in ('sessions', 'pending_startup', 'pending_result')):
        rows = api.call('chat/services/')['items'] if api else []
        service = next((row for row in rows if row['id'] == journal.state['service_id']), None)
        if not service or service.get('provider') != provider or service.get('working_directory') != binding['cwd']:
            raise ValueError('Cannot verify the existing journal against this website/agent/working directory. Use its original settings; no saved sessions were changed.')
    journal.state['binding'] = binding
    journal.save()
