#!/usr/bin/env python3
"""Test an offline install and real stdio MCP connection using a synthetic local API."""
import argparse
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from mcp import Client
from mcp.client.stdio import StdioServerParameters


def run(command, **kwargs):
    result = subprocess.run(command, capture_output=True, text=True, timeout=120, **kwargs)
    if result.returncode:
        raise RuntimeError(result.stdout[-4000:] + result.stderr[-4000:])
    return result


async def verify(bundle):
    token = 'synthetic-bundle-test-not-a-real-credential'
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get('Authorization') != 'Bearer ' + token:
                self.send_response(401); self.end_headers()
                return
            requests.append(self.path)
            data = [] if self.path == '/api/papers/' else {'synthetic': True}
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix='mcp copied client ') as temporary:
            root = Path(temporary) / 'portable client'
            shutil.copytree(bundle, root)
            assert not (root / '.venv').exists(), 'Test the distributable, not an already-installed venv.'
            # Block any accidental external package request during offline setup.
            env = {key: value for key, value in os.environ.items() if not key.startswith('PAPER_') and key not in ('PYTHONHOME', 'PYTHONPATH')}
            env.update(HTTP_PROXY='http://127.0.0.1:1', HTTPS_PROXY='http://127.0.0.1:1', ALL_PROXY='http://127.0.0.1:1')
            installed = run([sys.executable, str(root / 'setup.py')], env=env)
            assert 'No broken requirements found' in installed.stdout
            python = root / '.venv/bin/python'
            source = root / 'mcp_server.py'
            help_result = run([str(python), str(source), '--help'], env=env)
            assert 'PAPER_API_TOKEN' in help_result.stdout
            private = Path(temporary) / 'synthetic token'; private.write_text(token)
            private.chmod(0o600)
            origin = f'http://127.0.0.1:{server.server_port}'
            checked = run([str(root / 'run.sh'), '--url', origin, '--token-file', str(private), '--check'], cwd='/', env=env)
            assert 'Accessible papers: 0' in checked.stdout
            assert token not in checked.stdout + checked.stderr
            parameters = StdioServerParameters(command=str(python), args=[str(source), '--url', origin, '--token-file', str(private)])
            async with Client(parameters, mode='legacy', read_timeout_seconds=20) as client:
                names = {tool.name for tool in (await client.list_tools()).tools}
                assert {'papertrail_overview', 'papertrail_api_schema', 'papertrail_stage'} <= names
                result = await client.call_tool('papertrail_overview', {})
                assert not result.is_error
                assert result.structured_content['papers']['data'] == []
                assert 'Content changes require a draft' in result.structured_content['workflow']
                assert token not in str(result)
            assert requests == ['/api/capabilities/', '/api/papers/'] * 2, requests
            return {'copied_directory_install': True, 'offline_dependencies': True,
                    'spaces_in_paths': True, 'stdio_tools': len(names), 'read_only_check': True,
                    'synthetic_api_requests': requests, 'real_credentials_used': False}
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(verify(args.bundle.resolve())), indent=2))
