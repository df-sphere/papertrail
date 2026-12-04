"""Run the preview, Git and email workers; stop all if any process exits."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from runtime_lock import RuntimeInUse, RuntimeLock, check_available
from config.environment import load_config


def supervise(commands):
    children = []
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    previous = {kind: signal.signal(kind, stop) for kind in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    try:
        for command in commands:
            children.append(subprocess.Popen(command, start_new_session=True))
        while not stopping:
            for child in children:
                code = child.poll()
                if code is not None:
                    return code or 1
            time.sleep(0.1)
        return 0
    finally:
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 5
        for child in children:
            try:
                child.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
        for kind, handler in previous.items():
            signal.signal(kind, handler)


def main(port=8765):
    # Resolve the same private installation config as Django before acquiring
    # locks; production code directories are deliberately read-only.
    load_config()
    os.chdir(Path(__file__).resolve().parent)
    runtime = Path(os.environ.get('PAPER_RUNTIME', Path.cwd() / '.runtime/preview'))
    try:
        # Check legacy/standalone workers before taking the service lock. The lock
        # itself arbitrates simultaneous starts before any web/Git child is spawned.
        check_available(runtime)
        with RuntimeLock(runtime / 'service.lock', port=port):
            result = supervise([
                [sys.executable, '-m', 'uvicorn', 'config.asgi:application', '--host', '127.0.0.1', '--port', str(port), '--no-access-log', '--proxy-headers', '--forwarded-allow-ips', '127.0.0.1,::1'],
                [sys.executable, 'manage.py', 'sync_upstream'],
                [sys.executable, 'manage.py', 'send_notifications'],
            ])
    except RuntimeInUse as error:
        print(str(error), file=sys.stderr)
        result = 1
    return result


if __name__ == '__main__':
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8765))
