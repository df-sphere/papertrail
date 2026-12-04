"""Cross-host runtime ownership, held for the lifetime of the supervised service."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import socket
import sys
import time


class RuntimeInUse(RuntimeError):
    pass


def describe(path):
    try:
        data = json.loads(path.read_text())
        host = data.get('host', '')
        if not isinstance(host, str) or not host or any(c.isspace() for c in host):
            raise ValueError()
        label = 'Papertrail' if path.name == 'service.lock' else 'The email worker'
        return (f'{label} is already running on {host} (PID {data.get("pid", "unknown")}). '
                f'Run ./run.sh -stop or -start on {host}. No other service was stopped.')
    except (OSError, ValueError, TypeError, AttributeError):
        return ('This shared runtime is already in use by another service. '
                'Run ./run.sh on the host where Papertrail was started. No other service was stopped.')


class RuntimeLock:
    def __init__(self, path, *, port=None):
        self.path, self.port, self.stream = Path(path), port, None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.stream = self.path.open('a+')
        try:
            fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.stream.close(); self.stream = None
            raise RuntimeInUse(describe(self.path)) from None
        try:
            os.fchmod(self.stream.fileno(), 0o600)
            self.stream.seek(0); self.stream.truncate()
            json.dump({'host': socket.getfqdn(), 'pid': os.getpid(), 'port': self.port}, self.stream)
            self.stream.flush(); os.fsync(self.stream.fileno())
        except BaseException:
            self.stream.close(); self.stream = None
            raise
        return self

    def __exit__(self, *_):
        if self.stream is not None:
            self.stream.close(); self.stream = None
        # Never unlink a lock file: another process may already have its inode open.


def check_available(runtime):
    for name in ('service.lock', 'email-worker.lock'):
        path = Path(runtime) / name
        try:
            stream = path.open('r+')
        except FileNotFoundError:
            continue
        with stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeInUse(describe(path)) from None


def main(argv=None):
    parser = argparse.ArgumentParser(description='Check shared runtime ownership without starting or stopping processes.')
    parser.add_argument('action', choices=('check', 'wait'))
    parser.add_argument('runtime', type=Path)
    args = parser.parse_args(argv)
    deadline = time.monotonic() + (10 if args.action == 'wait' else 0)
    while True:
        try:
            check_available(args.runtime)
            return 0
        except RuntimeInUse as error:
            if time.monotonic() >= deadline:
                print(str(error), file=sys.stderr)
                return 1
            time.sleep(0.1)


if __name__ == '__main__':
    sys.exit(main())
