"""Run the preview and durable Git worker together; stop both if either exits."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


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


if __name__ == '__main__':
    os.chdir(Path(__file__).resolve().parent)
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    sys.exit(supervise([
        [sys.executable, '-m', 'uvicorn', 'config.asgi:application', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
        [sys.executable, 'manage.py', 'sync_upstream'],
    ]))
