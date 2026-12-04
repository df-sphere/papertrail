"""Opt-in native integration against a disposable, private PostgreSQL cluster.

Set PAPER_TEST_PG_SOCKET, PAPER_TEST_PG_PORT, PAPER_TEST_PG_USER, PAPER_TEST_PG_BIN
and PAPER_TEST_CADDY. The cluster user must be allowed to create test databases.
Only randomly named databases created by this suite are dropped. Caddy uses an
ephemeral local CA and never installs it in the machine's trust store.
"""
from contextlib import contextmanager
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler, HTTPSHandler, HTTPCookieProcessor
import uuid

import psycopg
from psycopg import sql
from deploy.manage import unpack_runtime
from deploy.templates import caddyfile

APP = Path(__file__).resolve().parent


@unittest.skipUnless(os.environ.get('PAPER_TEST_PG_SOCKET'), 'Requires a disposable PostgreSQL test cluster')
class NativeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='papertrail-native-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runtime = self.root / 'runtime'; self.runtime.mkdir(mode=0o700)
        self.database = 'papertrail_test_' + uuid.uuid4().hex
        self.role = 'papertrail_role_' + uuid.uuid4().hex
        self.pg = dict(host=os.environ['PAPER_TEST_PG_SOCKET'], port=os.environ['PAPER_TEST_PG_PORT'],
                       user=os.environ['PAPER_TEST_PG_USER'])
        with psycopg.connect(dbname='postgres', autocommit=True, **self.pg) as db:
            db.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS').format(sql.Identifier(self.role)))
            db.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(self.database), sql.Identifier(self.role)))
        self.addCleanup(self.drop_database)
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps({
            'PAPER_PRODUCTION': 'true', 'PAPER_SECRET_KEY': secrets.token_urlsafe(64),
            'PAPER_HOSTS': 'localhost', 'PAPER_RUNTIME': str(self.runtime),
            'PAPER_LATEX_ROOT': str(APP / '.runtime/latex'), 'PAPER_DEMO_LOGIN': '0',
            'PGDATABASE': self.database, 'PGUSER': self.role,
            'PGHOST': self.pg['host'], 'PGPORT': self.pg['port'], 'PGSSLMODE': 'disable',
        }))
        self.config.chmod(0o600)
        self.env = {**os.environ, 'PAPER_CONFIG_FILE': str(self.config), 'PYTHONDONTWRITEBYTECODE': '1'}
        # Start at the previously shipped schema, then test the actual upgrade.
        self.manage('migrate', 'workspace', '0025', '--noinput')
        self.password = secrets.token_urlsafe(24)
        self.manage('bootstrap_root', '--password-stdin', input=self.password + '\n')

    def drop_database(self):
        with psycopg.connect(dbname='postgres', autocommit=True, **self.pg) as db:
            db.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(self.database)))
            db.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(self.role)))

    def command(self, *args, input=None, check=True, env=None):
        result = subprocess.run(args, input=input, capture_output=True, text=True,
                                env=env or self.env, cwd=APP, timeout=120)
        if check and result.returncode:
            self.fail(result.stderr[-4000:])
        return result

    def manage(self, *args, **kwargs):
        return self.command(sys.executable, str(APP / 'manage.py'), *args, **kwargs)

    def python(self, source):
        return self.command(sys.executable, '-c',
            "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); import django; django.setup(); " + source)

    def test_schema_upgrade_preserves_accounts_preferences_comments_and_backup_roundtrip(self):
        paper = str(uuid.uuid4())
        self.python("from django.contrib.auth import get_user_model; from workspace.models import UserPreferences, DiscussionLog, DiscussionEvent; import uuid; "
                    "u=get_user_model().objects.get(username='root'); UserPreferences.objects.create(user=u,dark_mode=True,pdf_zoom=125); "
                    f"p=DiscussionLog.objects.create(paper_id='{paper}',revision=1); "
                    "DiscussionEvent.objects.create(paper=p,sequence=1,request_id=uuid.uuid4(),value={'comment':'Preserve this review'})")
        (self.runtime / 'manuscript.tex').write_text('Durable paper artifact')
        before = self.python("from django.contrib.auth import get_user_model; print(get_user_model().objects.get(username='root').password)").stdout
        self.assertNotEqual(self.manage('check_installation', check=False).returncode, 0)
        self.manage('migrate', '--noinput')
        self.assertIn('No migrations to apply', self.manage('migrate', '--noinput').stdout)
        self.manage('check', '--deploy', '--fail-level', 'WARNING')
        self.manage('check_installation', '--latex')
        with psycopg.connect(dbname='postgres', autocommit=True, **self.pg) as db:
            db.execute(sql.SQL('ALTER ROLE {} CREATEDB').format(sql.Identifier(self.role)))
        privileged = self.manage('check_installation', check=False)
        self.assertNotEqual(privileged.returncode, 0); self.assertIn('privileges', privileged.stderr)
        with psycopg.connect(dbname='postgres', autocommit=True, **self.pg) as db:
            db.execute(sql.SQL('ALTER ROLE {} NOCREATEDB').format(sql.Identifier(self.role)))
        self.manage('bootstrap_root', '--password-stdin', input='Unused-new-password-829!7\n')
        after = self.python("from django.contrib.auth import get_user_model; print(get_user_model().objects.get(username='root').password)").stdout
        self.assertEqual(before, after)
        with psycopg.connect(dbname=self.database, **self.pg) as db:
            index = db.execute("SELECT indexdef FROM pg_indexes WHERE tablename='workspace_loginattempt'").fetchall()
            self.assertTrue(any('(started_at)' in row[0] for row in index))
            db.execute("INSERT INTO django_migrations(app,name,applied) VALUES ('workspace','9999_future',CURRENT_TIMESTAMP)")
        refusal = self.manage('check_installation', check=False)
        self.assertNotEqual(refusal.returncode, 0); self.assertIn('unknown/newer', refusal.stderr)
        with psycopg.connect(dbname=self.database, **self.pg) as db:
            db.execute("DELETE FROM django_migrations WHERE name='9999_future'")
        binary = Path(os.environ['PAPER_TEST_PG_BIN'])
        database_args = ['--host=' + self.pg['host'], '--port=' + self.pg['port'], '--username=' + self.role]
        dump = self.root / 'database.dump'
        self.command(str(binary / 'pg_dump'), *database_args, '--format=custom', '--no-owner', '--no-privileges', '--file=' + str(dump), self.database)
        import tarfile
        archive_path = self.root / 'runtime.tar.gz'
        with tarfile.open(archive_path, 'w:gz') as archive:
            archive.add(self.runtime / 'manuscript.tex', arcname='manuscript.tex')
        self.python("from workspace.models import UserPreferences, DiscussionEvent; UserPreferences.objects.update(dark_mode=False); DiscussionEvent.objects.all().delete()")
        self.command(str(binary / 'pg_restore'), *database_args, '--clean', '--if-exists', '--exit-on-error', '--no-owner', '--no-privileges', '--dbname=' + self.database, str(dump))
        value = self.python("from workspace.models import UserPreferences, DiscussionEvent; assert UserPreferences.objects.get().dark_mode; assert UserPreferences.objects.get().pdf_zoom == 125; assert DiscussionEvent.objects.get().value['comment'] == 'Preserve this review'")
        self.assertEqual(value.returncode, 0)
        unpack_runtime(archive_path, self.root / 'restored-files')
        self.assertEqual((self.root / 'restored-files/manuscript.tex').read_text(), 'Durable paper artifact')
        self.manage('check_installation')

    @contextmanager
    def process(self, args, env, logfile):
        with logfile.open('w') as log:
            process = subprocess.Popen(args, cwd=APP, env=env, stdout=log, stderr=log)
            try:
                yield process
            finally:
                process.terminate()
                try: process.wait(timeout=15)
                except subprocess.TimeoutExpired: process.kill(); process.wait()

    def test_real_https_proxy_sessions_mcp_and_supervisor_runtime(self):
        if not os.environ.get('PAPER_TEST_CADDY'): self.skipTest('Requires a Caddy executable')
        self.manage('migrate', '--noinput')
        token = self.python("from django.contrib.auth import get_user_model; from workspace.auth import issue_agent; print(issue_agent(get_user_model().objects.get(username='root'),'TLS test',[])[1])").stdout.strip()
        def free_port():
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0)); return listener.getsockname()[1]
        backend, tls_port = free_port(), free_port()
        origin = f'https://localhost:{tls_port}'
        config = caddyfile(f'localhost:{tls_port}').replace('127.0.0.1:8765', f'127.0.0.1:{backend}')
        config = config.replace('admin off', 'admin off\n    skip_install_trust\n    auto_https disable_redirects')
        config = config.replace(f'localhost:{tls_port} {{', f'https://localhost:{tls_port} {{\n    bind 127.0.0.1\n    tls internal', 1)
        caddy_config = self.root / 'Caddyfile'; caddy_config.write_text(config)
        caddy_env = {**os.environ, 'HOME': str(self.root), 'XDG_DATA_HOME': str(self.root / 'caddy-data'), 'XDG_CONFIG_HOME': str(self.root / 'caddy-config')}
        with self.process([sys.executable, str(APP / 'serve.py'), str(backend)], self.env, self.root / 'app.log') as app, \
             self.process([os.environ['PAPER_TEST_CADDY'], 'run', '--config', str(caddy_config), '--adapter', 'caddyfile'], caddy_env, self.root / 'caddy.log') as proxy:
            ca = self.root / 'caddy-data/caddy/pki/authorities/local/root.crt'
            deadline = time.monotonic() + 30
            cookies = http.cookiejar.CookieJar()
            opener = None
            while time.monotonic() < deadline:
                self.assertIsNone(app.poll(), (self.root / 'app.log').read_text()[-2000:])
                self.assertIsNone(proxy.poll(), (self.root / 'caddy.log').read_text()[-2000:])
                if ca.exists():
                    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(cafile=str(ca))), HTTPCookieProcessor(cookies))
                    try:
                        with opener.open(origin + '/healthz/', timeout=1) as response:
                            if response.status == 200: break
                    except (URLError, OSError): pass
                time.sleep(.2)
            else: self.fail('HTTPS readiness failed: ' + (self.root / 'app.log').read_text()[-2000:])
            self.assertTrue((self.runtime / 'service.lock').exists())
            with self.assertRaises(URLError):
                build_opener(ProxyHandler({})).open(origin + '/healthz/', timeout=5)
            def request(path, data=None, headers=None):
                req = Request(origin + path, json.dumps(data).encode() if data is not None else None,
                              {'Content-Type': 'application/json', **(headers or {})})
                try: return opener.open(req, timeout=10)
                except HTTPError as error: return error
            with request('/api/session/', headers={'X-Forwarded-Proto': 'http', 'X-Forwarded-For': '203.0.113.9'}) as response:
                self.assertEqual(response.status, 200)  # Spoofed HTTP must not cause a redirect loop.
                self.assertEqual(response.headers['Strict-Transport-Security'], 'max-age=3600')
                csrf = json.load(response)['csrf']
            body = {'username': 'root', 'password': self.password}
            with request('/api/login/', body) as response: self.assertEqual(response.status, 403)
            with request('/api/login/', body, {'X-CSRFToken': csrf, 'Origin': origin}) as response:
                self.assertEqual(response.status, 200)
                self.assertIn('Secure', response.headers.get('Set-Cookie', '') + str(response.headers))
            session = next(cookie for cookie in cookies if cookie.name == 'sessionid')
            self.assertTrue(session.secure); self.assertTrue(session.has_nonstandard_attr('HttpOnly'))
            payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}
            headers = {'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-11-25', 'Origin': origin}
            with request('/mcp', payload, headers) as response: self.assertEqual(response.status, 401)
            headers['Authorization'] = 'Bearer ' + token
            with request('/mcp', payload, {**headers, 'Origin': 'https://other.example'}) as response: self.assertEqual(response.status, 403)
            with request('/mcp', payload, headers) as response:
                self.assertEqual(response.status, 200)
                self.assertIn('max-age=3600', response.headers['Strict-Transport-Security'])
                self.assertGreater(len(json.load(response)['result']['tools']), 0)


if __name__ == '__main__': unittest.main()
