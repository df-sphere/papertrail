"""Strict flags and optional private installation configuration (never shell code)."""
import json
import os
from pathlib import Path
import re
import stat

CONFIG_KEYS = frozenset({
    'PAPER_PRODUCTION', 'PAPER_DEMO_LOGIN', 'PAPER_SECRET_KEY', 'PAPER_HOSTS',
    'PAPER_RUNTIME', 'PAPER_LATEX_ROOT', 'PAPER_SSH_KNOWN_HOSTS',
    'PAPER_PUBLIC_URL', 'PAPER_EMAIL_CONFIG', 'PAPER_EMAIL_FROM', 'RESEND_API_KEY',
    'PGDATABASE', 'PGUSER', 'PGPASSWORD', 'PGHOST', 'PGPORT', 'PGSSLMODE', 'PGSSLROOTCERT',
})


def load_config():
    name = os.environ.get('PAPER_CONFIG_FILE')
    if not name:
        return
    path = Path(name)
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.geteuid())
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError()
        values = json.loads(path.read_text())
        if (not isinstance(values, dict) or set(values) - CONFIG_KEYS
                or any(not isinstance(value, str) or '\0' in value for value in values.values())):
            raise ValueError()
    except (OSError, ValueError):
        raise RuntimeError('PAPER_CONFIG_FILE must be a private regular JSON file owned by the service user or root (0600).') from None
    # A named installation is authoritative; ambient shell variables must not turn
    # a production installation into a preview or point it at another database.
    for key in CONFIG_KEYS:
        os.environ.pop(key, None)
    os.environ.update(values)


def flag(name, default=False):
    value = os.environ.get(name, '1' if default else '0').strip().lower()
    if value not in ('1', '0', 'true', 'false'):
        raise RuntimeError(f'{name} must be 1/0 or true/false.')
    return value in ('1', 'true')


def validate_production(secret, hosts, runtime):
    if len(secret) < 50 or len(set(secret)) < 5 or secret.startswith('django-insecure-'):
        raise RuntimeError('Production requires a random PAPER_SECRET_KEY of at least 50 characters.')
    if not os.environ.get('PAPER_HOSTS') or any(
        not re.fullmatch(r'(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)*[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?', host)
        or len(host) > 253 for host in hosts
    ):
        raise RuntimeError('Production requires explicit PAPER_HOSTS without wildcards, URLs or ports.')
    if not os.environ.get('PAPER_RUNTIME') or not runtime.is_absolute():
        raise RuntimeError('Production requires an absolute persistent PAPER_RUNTIME directory.')
    if flag('PAPER_DEMO_LOGIN') or (runtime / 'demo-access.json').exists():
        raise RuntimeError('Production cannot use demo login or a seeded preview runtime. Use a separate installation.')
    if flag('PAPER_ALLOW_LOCAL_GIT_REMOTES'):
        raise RuntimeError('Production cannot enable local Git remotes.')

    database_host = os.environ.get('PGHOST', '')
    if database_host and not database_host.startswith('/') and database_host not in ('127.0.0.1', 'localhost', '::1'):
        if os.environ.get('PGSSLMODE') != 'verify-full':
            raise RuntimeError('Remote PostgreSQL requires PGSSLMODE=verify-full and a trusted server certificate.')
