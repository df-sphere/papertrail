"""Read an optional owner-only sender file; environment variables take precedence."""
import json
import os
import stat
from pathlib import Path

FIELDS = ('RESEND_API_KEY', 'PAPER_EMAIL_FROM', 'PAPER_PUBLIC_URL')


def load_email_settings(runtime):
    path = Path(os.environ.get('PAPER_EMAIL_CONFIG', Path(runtime) / 'email-sender.json'))
    values = {}
    if path.exists():
        mode = path.stat()
        if mode.st_uid != os.getuid() or stat.S_IMODE(mode.st_mode) & 0o077:
            raise RuntimeError('Email sender file must be owned by the service user with permissions 0600.')
        try:
            values = json.loads(path.read_text())
            if not isinstance(values, dict) or set(values) - set(FIELDS) or any(not isinstance(v, str) for v in values.values()):
                raise ValueError()
        except (ValueError, OSError):
            raise RuntimeError('Invalid email sender configuration file.') from None
    return {key: os.environ.get(key, values.get(key, '')) for key in FIELDS}
