#!/usr/bin/env python3
"""Outbound Papertrail worker. Uses an existing terminal-agent login, not a website model key."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4, uuid5, NAMESPACE_URL
from urllib.parse import urlencode

from mcp_server import Service, MONITORING
from worker_runtimes import CodexRuntime, ClaudeRuntime, Cancelled


class APIError(Exception):
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, url, token):
        self.url, self.token = url, token

    def call(self, path, body=None, *, method=None, identity=None):
        client = Service(self.url, self.token)
        client.timeout = 10
        result = client.request(path, method or ('GET' if body is None else 'POST'), body,
                                identity or (str(uuid4()) if body is not None else None))
        if not result['ok']:
            error = result.get('error', {})
            raise APIError(str(error.get('detail', error)), result['status'])
        return result['data']


def load_paper_context(url, job):
    """Preload the exact selected commit, with the short-lived request credential."""
    context = job['context']
    branch, commit = context.get('branch'), context.get('base_commit')
    if not branch or not commit:
        raise ValueError('The request is missing its selected paper branch or commit.')
    path = f'papers/{job["paper_id"]}/?'+urlencode({'branch': branch, 'commit': commit})
    client = Client(url, job['token'])
    record = client.call(path)
    if record.get('id') != commit:
        raise ValueError('Paper context does not match the selected commit. Refresh the chat context.')
    state = record['state']
    discussion_path = f'papers/{job["paper_id"]}/discussions/?' + urlencode({'branch': branch, 'commit': commit})
    discussions = client.call(discussion_path)
    if (discussions.get('paper_id') != job['paper_id'] or discussions.get('branch') != branch
            or discussions.get('commit_id') != commit):
        raise ValueError('Discussion context does not match the selected paper branch/commit.')
    return {'read_path': path, 'paper_id': job['paper_id'], 'branch': branch,
            'commit': commit, 'current_head': record.get('current_head'),
            'title': state.get('title', ''), 'description': state.get('description', ''),
            'synthetic': state.get('synthetic', False), 'manuscript': state.get('manuscript'),
            'sections': state.get('tabs', {}), 'experiments': state.get('experiments', {}),
            'workspace_metadata': {key: value for key, value in state.items()
                if key not in ('title', 'description', 'synthetic', 'manuscript', 'tabs', 'experiments')},
            'discussion_read_path': discussion_path, 'discussions': discussions}


def poll_interval(value):
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError('Poll interval must be a number from 1 to 60 seconds.') from None
    if not math.isfinite(seconds) or not 1 <= seconds <= 60:
        raise argparse.ArgumentTypeError('Poll interval must be a number from 1 to 60 seconds.')
    return seconds


class Journal:
    def __init__(self, directory):
        self.directory = Path(directory).expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.directory, 0o700)
        self.lock_file = (self.directory/'worker.lock').open('a+')
        os.chmod(self.directory/'worker.lock', 0o600)
        try:
            fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock_file.close()
            raise ValueError('A worker already uses this state directory. Stop it before restarting.')
        self.path = self.directory/'state.json'
        self.guard = threading.RLock()
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {'service_id': str(uuid4()), 'sessions': {}}
        self.save()

    def save(self):
        with self.guard:
            tmp = self.path.with_suffix('.tmp')
            descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, 'w') as stream:
                json.dump(self.state, stream, indent=2)
                stream.flush(); os.fsync(stream.fileno())
            os.replace(tmp, self.path)


def check_runtime(provider, executable, python, cwd):
    if not Path(cwd).is_dir():
        return False, 'Working directory does not exist.'
    if not shutil.which(executable):
        return False, f'{provider} executable not found. Install it or provide --executable.'
    try:
        deps = subprocess.run([python, '-c', 'from mcp.server import MCPServer'], capture_output=True, timeout=20)
        if deps.returncode:
            return False, 'The MCP Python environment is missing requirements-mcp.txt dependencies.'
        command = [executable, 'login', 'status'] if provider == 'codex' else [executable, 'auth', 'status']
        result = subprocess.run(command, cwd=cwd, capture_output=True, timeout=30)
        if result.returncode:
            return False, f'{provider} is not authenticated. Sign in locally and restart/check the worker.'
        if provider == 'claude':
            try:
                if json.loads(result.stdout).get('loggedIn') is False:
                    return False, 'Claude is not signed in.'
            except ValueError:
                return False, 'Claude auth status did not return supported JSON. Update Claude Code.'
        return True, ''
    except (OSError, subprocess.TimeoutExpired):
        return False, f'Could not check {provider} and its MCP environment.'


class Worker:
    def __init__(self, api, journal, args):
        self.api, self.journal, self.args = api, journal, args
        self.service_id, self.instance = journal.state['service_id'], str(uuid4())
        self.stop = threading.Event()
        self.cancelled = threading.Event()
        self.current = None
        self.runtime_ready, self.runtime_error = False, ''
        self.last_contact = time.monotonic()
        self.last_progress = 0
        self.poll_seconds = poll_interval(getattr(args, 'poll_interval', MONITORING['worker_idle_poll_seconds']))
        self.event_guard = threading.RLock()
        self.runtime = (CodexRuntime if args.agent == 'codex' else ClaudeRuntime)(
            args.executable or args.agent, args.mcp_python, args.cwd, api.url)

    def register(self):
        self.runtime_ready, self.runtime_error = check_runtime(self.args.agent, self.args.executable or self.args.agent,
                                                              self.args.mcp_python, self.args.cwd)
        return self.api.call('chat/services/', {'id': self.service_id, 'instance': self.instance,
            'provider': self.args.agent, 'label': self.args.label or self.args.agent.title(),
            'machine': os.uname().nodename, 'working_directory': self.args.cwd,
            'runtime_ready': self.runtime_ready, 'error': self.runtime_error})

    def heartbeat(self):
        while not self.stop.wait(MONITORING['worker_heartbeat_seconds']):
            try:
                self.api.call(f'chat/services/{self.service_id}/', {'instance': self.instance,
                    'runtime_ready': self.runtime_ready, 'error': self.runtime_error})
                self.last_contact = time.monotonic()
                if self.current:
                    state = self.event('status')
                    if state['job']['status'] not in ('running', 'waiting_input', 'waiting_approval'):
                        self.cancelled.set()
            except Exception as error:
                if isinstance(error, APIError) and error.status in (401, 403, 409):
                    self.cancelled.set(); self.stop.set()
                elif isinstance(error, APIError) and error.status == 404 and self.current:
                    # Revoking one paper hides its active job. Cancel that run;
                    # the service can still handle other authorized papers.
                    self.cancelled.set()
                if time.monotonic()-self.last_contact > 60:
                    self.cancelled.set()

    def event(self, action, **values):
        job = self.current
        if not job:
            raise Cancelled('No active worker request.')
        return self.api.call(f'chat/jobs/{job["id"]}/', {'action': action, 'instance': job.get('instance', self.instance),
            'claim': job['claim'], 'event_id': str(uuid4()), **values})

    def progress(self, text):
        if time.monotonic()-self.last_progress > 2:
            self.last_progress = time.monotonic()
            self.event('progress', detail=text[:2000])

    def session(self, identity):
        with self.event_guard:
            job = self.current
            previous = self.journal.state['sessions'].get(job['chat_id'])
            self.journal.state['sessions'][job['chat_id']] = identity
            self.journal.save()
            if job.get('session_id') != identity:
                self.event('session', session_id=identity)
                job['session_id'] = identity
            if previous != identity:
                print(f'Chat {job["chat_id"]}\nAgent session {identity}', flush=True)

    def native_id(self):
        with self.event_guard:
            chat = self.current['chat_id']
            identities = self.journal.state.setdefault('initializing', {})
            identities.setdefault(chat, str(uuid4()))
            self.journal.save()
            return identities[chat]

    def approval(self, runtime_id, kind, payload):
        with self.event_guard:
            item = self.event('approval', runtime_id=runtime_id, kind=kind, payload=payload)
        deadline = time.monotonic()+1800
        while not self.cancelled.wait(1) and not self.stop.is_set():
            if time.monotonic() > deadline:
                return {'status': 'deny', 'answer': {}}
            state = self.event('status')
            if state['job']['status'] not in ('running', 'waiting_input', 'waiting_approval'):
                raise Cancelled('The request is no longer active.')
            answer = next((a for a in state['approvals'] if a['id'] == item['id']), None)
            if answer and answer['status'] != 'pending':
                if answer['status'] == 'cancel':
                    self.cancelled.set(); raise Cancelled('Cancelled by the owner.')
                self.event('progress', detail='Continuing after your decision')
                return answer
        raise Cancelled('Worker stopped while waiting for a decision.')

    def create_startup_chat(self):
        if not self.args.paper_id:
            return
        base = f'papers/{self.args.paper_id}/chat/'
        if self.args.session_id:
            rows = self.api.call(base+'?archived=1')['items']
            existing = next((r for r in rows if r['service_id'] == self.service_id and (
                r['session_id'] == self.args.session_id or
                (r.get('job') or {}).get('context', {}).get('resume_session') == self.args.session_id)), None)
            if existing:
                print(f'Existing chat {existing["id"]}; session {existing["session_id"]}. Resume it in the website if paused.', flush=True)
                return
        body = {'service_id': self.service_id, 'branch': self.args.branch,
                'session_id': self.args.session_id or '', 'title': self.args.title or 'New conversation'}
        pending = self.journal.state.get('pending_startup')
        if not pending or pending['path'] != base or pending['body'] != body:
            pending = {'path': base, 'body': body, 'identity': str(uuid4())}
            self.journal.state['pending_startup'] = pending; self.journal.save()
        created = self.api.call(base, body, identity=pending['identity'])
        self.journal.state.pop('pending_startup', None); self.journal.save()
        print(f'Created chat {created["id"]}; initializing agent session.', flush=True)

    def process(self, job):
        self.current = job
        self.cancelled.clear()
        stored = self.journal.state['sessions'].get(job['chat_id'])
        if not job.get('session_id') and stored:
            job['context']['resume_session'] = stored
        try:
            self.progress('Reading paper and experiment context…')
            job['paper_context'] = load_paper_context(self.api.url, job)
            if self.cancelled.is_set() or self.stop.is_set():
                raise Cancelled('Request stopped while reading context.')
            text = self.runtime.run(job, self, self.cancelled)
            action = 'complete'
        except Cancelled:
            try:
                self.event('release')
            except Exception:
                pass
            return
        except Exception as error:
            text, action = str(error), 'fail'
        finally:
            # The runtime closes its subprocess group before the slot is released.
            pass
        # Keep the final response before attempting delivery. Retries reuse its ID;
        # they never re-run the agent to recover an uncertain HTTP response.
        event = {'action': action, 'instance': self.instance, 'claim': job['claim'],
                 'event_id': str(uuid4()), 'body': self.redact(text)[:100000]}
        self.journal.state['pending_result'] = {'job_id': job['id'], 'event': event}
        self.journal.save()
        self.deliver_result()

    def redact(self, text):
        value = str(text).replace(self.api.token, '[worker credential]')
        if self.current:
            value = value.replace(self.current.get('token', '\0'), '[request credential]')
        return value

    def deliver_result(self):
        pending = self.journal.state.get('pending_result')
        if not pending:
            return
        self.api.call(f'chat/jobs/{pending["job_id"]}/', pending['event'])
        self.journal.state.pop('pending_result', None); self.journal.save()

    def run(self):
        self.register()
        print(f'Papertrail {self.args.agent} service: {self.service_id}\nWorking directory: {self.args.cwd}', flush=True)
        print(f'Checking private chat and enabled room/comment requests every {self.poll_seconds:g} seconds when idle; one active request at a time.', flush=True)
        if self.runtime_error:
            print(self.runtime_error, flush=True)
        self.create_startup_chat()
        heartbeat = threading.Thread(target=self.heartbeat, daemon=True); heartbeat.start()
        try:
            while not self.stop.is_set():
                try:
                    if self.journal.state.get('pending_result'):
                        try:
                            self.deliver_result()
                        except APIError as error:
                            if error.status in (401, 403, 409):
                                self.journal.state['undelivered_result'] = self.journal.state.pop('pending_result')
                                self.journal.save()
                                print('A retained result could not be confirmed. Inspect the interrupted chat before resuming.', flush=True)
                            else:
                                raise
                    if not self.runtime_ready:
                        self.runtime_ready, self.runtime_error = check_runtime(self.args.agent,
                            self.args.executable or self.args.agent, self.args.mcp_python, self.args.cwd)
                        self.stop.wait(10); continue
                    result = self.api.call(f'chat/services/{self.service_id}/claim/', {'instance': self.instance})
                    if result['job']:
                        self.process(result['job'])
                        self.current = None
                    else:
                        self.stop.wait(self.poll_seconds)
                except (APIError, ValueError, OSError, TimeoutError) as error:
                    print('Worker: '+self.redact(error), file=sys.stderr, flush=True)
                    if isinstance(error, APIError) and error.status in (401, 403, 409):
                        self.stop.set()
                    self.current = None
                    self.stop.wait(5)
        finally:
            self.stop.set(); self.cancelled.set()
            heartbeat.join(timeout=12)
            try:
                self.api.call(f'chat/services/{self.service_id}/', {'instance': self.instance,
                    'action': 'stop', 'runtime_ready': False, 'error': 'Worker stopped. Start it to receive messages.'})
            except Exception:
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--agent', choices=('codex', 'claude'), required=True)
    parser.add_argument('--api-url', default=os.environ.get('PAPER_API_URL', 'http://127.0.0.1:8766'))
    parser.add_argument('--token-file', help='Private file containing a Papertrail agent token; otherwise PAPER_WORKER_TOKEN/PAPER_API_TOKEN.')
    parser.add_argument('--cwd', default=os.getcwd())
    parser.add_argument('--state-dir', help='Private persistent worker identity/session journal. Use a different directory for each service.')
    parser.add_argument('--mcp-python', default=sys.executable)
    parser.add_argument('--executable', help='Path to the terminal-agent executable.')
    parser.add_argument('--label', default='')
    parser.add_argument('--paper-id', help='Also create/open a chat for this paper when the service starts.')
    parser.add_argument('--branch', default='master')
    parser.add_argument('--session-id', help='Resume an existing native conversation; requires --paper-id.')
    parser.add_argument('--title', default='')
    parser.add_argument('--poll-interval', type=poll_interval, default=MONITORING['worker_idle_poll_seconds'],
                        help='Check queued private chat and enabled room/comment requests every N seconds when idle (1–60; default: 2). Running requests finish before the next is claimed; heartbeat remains every 5 seconds.')
    parser.add_argument('--check', action='store_true', help='Check runtime/login/MCP dependencies without registering or running a model turn.')
    args = parser.parse_args(argv)
    args.cwd = str(Path(args.cwd).expanduser().resolve())
    # Resolving a venv's Python symlink selects the base interpreter and loses
    # its installed MCP packages. Preserve the executable's venv path.
    args.mcp_python = os.path.abspath(os.path.expanduser(args.mcp_python))
    if args.session_id and not args.paper_id:
        parser.error('--session-id requires --paper-id.')
    if args.check:
        ready, problem = check_runtime(args.agent, args.executable or args.agent, args.mcp_python, args.cwd)
        print('Ready: runtime, login and MCP environment checked.' if ready else problem)
        return 0 if ready else 1
    token = Path(args.token_file).expanduser().read_text().strip() if args.token_file else (
        os.environ.get('PAPER_WORKER_TOKEN') or os.environ.get('PAPER_API_TOKEN', ''))
    Service(args.api_url, token)  # Validate origin and token before touching worker state.
    directory = args.state_dir or str(Path.home()/'.local'/'state'/'papertrail'/args.agent)
    journal = Journal(directory)
    worker = Worker(Client(args.api_url, token), journal, args)
    def stop(signum, frame):
        worker.stop.set(); worker.cancelled.set()
    signal.signal(signal.SIGTERM, stop); signal.signal(signal.SIGINT, stop)
    worker.run()
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, APIError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
