#!/usr/bin/env python3
"""Portable dedicated worker: polls website chats and enabled mentions with your local agent login."""
import os
from pathlib import Path
import subprocess
import sys

from agent_worker import argument_parser, main as worker_main, Client, APIError
from client_assets import provider_binary
from client_protocol import server_identity, state_directory
from mcp_server import Service, VERSION


def parser():
    result = argument_parser()
    result.prog = 'client_agent.sh'
    result.description = __doc__
    result.add_argument('--profile', default='default', help='Named independent service profile (default: default). Stable state is outside the extracted bundle, separated by website, agent and provider.')
    result.add_argument('--login', action='store_true', help='Open the selected provider login, then exit; no Papertrail token required. Never starts a model turn.')
    result.add_argument('--install-only', action='store_true', help='Prepare Python/MCP and the provider executable, then exit without login, API access or model turns.')
    result.add_argument('--no-install', action='store_true', help='Do not download a missing provider binary (Python/MCP bootstrap still runs).')
    result.add_argument('--version', action='version', version='Papertrail client '+VERSION)
    result.epilog = '''Examples:
  PAPER_API_URL=https://papers.example.org PAPER_API_TOKEN="$TOKEN" ./client_agent.sh --agent codex --cwd /work/research --paper-id UUID
  ./client_agent.sh --agent claude --login
  ./client_agent.sh --agent codex --token-file /private/token --paper-id UUID --new-session
  ./client_agent.sh --agent codex --token-file /private/token --paper-id UUID --session-id NATIVE_ID

Restart the SAME command/profile to keep its service, chat and native resume ID.
Without --paper-id, reopen the last selected startup chat; a fresh profile simply
listens for chats created on the website. --new-session creates a new website chat
and native conversation; it never deletes history. --session-id adopts an existing
native conversation. --chat-id selects an existing website chat of this service.
Distinct website chats and automatic inbox requests stay separate. Never run a
native conversation in two terminals at once. Stop with Ctrl-C or SIGTERM; keep
the terminal/process alive to receive requests. A reconnect does not replay
uncertain model turns. Use the website to review interrupted requests.

Environment: PAPER_API_URL (HTTPS origin or loopback HTTP), PAPER_WORKER_TOKEN
(preferred), PAPER_API_TOKEN (fallback); --token-file overrides both. Tokens are
not put in command-line arguments or journal files. PAPER_CLIENT_CACHE relocates
private runtime downloads; XDG_CACHE_HOME is respected. --state-dir overrides
the default ~/.local/state/papertrail/clients/<website+agent>/<provider>/<profile>.
Keep this state directory AND your native Codex/Claude session storage to resume.
Use the same --cwd on restart; select another profile for another working folder.

Archives contain Python, offline wheels and optionally official provider binaries.
The source checkout downloads missing dependencies; neither path needs sudo,
system Python, Node or a website installation. OS prerequisites: Bash, tar, curl
(for missing downloads), SHA-256 utility, a supported OS and CA certificates.
Linux archives require glibc 2.34+; macOS archives require macOS 13+ on Apple Silicon (Intel is not packaged).
Your own provider account/login and network access to Papertrail/provider are
still required. Private website credentials are created in Account & agents.
--check checks local runtime/login/MCP and, when a token is supplied, server
compatibility; it never registers, creates chats or runs a model turn.
Read README.md for copying, session recovery, supported versions and upgrades.'''
    import argparse
    result.formatter_class = argparse.RawDescriptionHelpFormatter
    return result


def main(argv=None):
    command = list(sys.argv[1:] if argv is None else argv)
    options = parser().parse_args(command)
    os.environ['DISABLE_AUTOUPDATER'] = '1'  # Provider versions are release-tested/pinned.
    if not Path(options.cwd).expanduser().is_dir():
        raise ValueError('--cwd must be an existing working directory.')
    if (options.session_id or options.chat_id) and not options.paper_id:
        raise ValueError('--session-id/--chat-id requires --paper-id.')
    root = Path(__file__).resolve().parent
    executable = provider_binary(root, options.agent, options.executable, not options.no_install)
    if options.install_only:
        print(f'Ready: {executable}\nSign in using ./client_agent.sh --agent {options.agent} --login')
        return 0
    if options.login:
        return subprocess.call([executable, *(['login'] if options.agent == 'codex' else ['auth', 'login'])])
    token = Path(options.token_file).expanduser().read_text().strip() if options.token_file else (
        os.environ.get('PAPER_WORKER_TOKEN') or os.environ.get('PAPER_API_TOKEN', ''))
    if token or not options.check:
        Service(options.api_url, token)
        identity = server_identity(Client(options.api_url, token))
        if not options.state_dir:
            options.state_dir = str(state_directory(identity, options.agent, options.profile))
    # Rebuild arguments from parsed values to avoid duplicate flags and quoting.
    forwarded = ['--agent', options.agent, '--api-url', options.api_url, '--cwd', options.cwd,
                 '--executable', executable, '--mcp-python', options.mcp_python,
                 '--branch', options.branch, '--poll-interval', str(options.poll_interval)]
    for name in ('token_file', 'state_dir', 'label', 'paper_id', 'session_id', 'chat_id', 'title'):
        if getattr(options, name):
            forwarded += ['--'+name.replace('_', '-'), str(getattr(options, name))]
    for name in ('new_session', 'check'):
        if getattr(options, name):
            forwarded += ['--'+name.replace('_', '-')]
    return worker_main(forwarded)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError, APIError, subprocess.SubprocessError) as error:
        print(f'Client: {error}', file=sys.stderr)
        raise SystemExit(1)
