import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from config.environment import flag, load_config, validate_production


class EnvironmentTests(unittest.TestCase):
    def test_boolean_flags_never_silently_enable_debug(self):
        for value, expected in [('true', True), ('1', True), ('false', False), ('0', False)]:
            with self.subTest(value=value), patch.dict(os.environ, {'PAPER_PRODUCTION': value}):
                self.assertEqual(flag('PAPER_PRODUCTION'), expected)
        with patch.dict(os.environ, {'PAPER_PRODUCTION': 'yes-typo'}), self.assertRaises(RuntimeError):
            flag('PAPER_PRODUCTION')

    def test_production_requires_secret_exact_hosts_and_persistent_runtime(self):
        with tempfile.TemporaryDirectory() as runtime, patch.dict(os.environ, {
            'PAPER_HOSTS': 'papers.example.org', 'PAPER_RUNTIME': runtime,
            'PAPER_DEMO_LOGIN': '0', 'PAPER_ALLOW_LOCAL_GIT_REMOTES': '0'}, clear=True):
            path = Path(runtime)
            valid = 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP'
            validate_production(valid, ['papers.example.org'], path)
            for secret, hosts in [('short', ['papers.example.org']), ('x' * 60, ['papers.example.org']),
                                  (valid, ['*']), (valid, ['.example.org']), (valid, ['example.org:443']),
                                  (valid, ['https://example.org']), (valid, [''])]:
                with self.subTest(secret_length=len(secret), hosts=hosts), self.assertRaises(RuntimeError):
                    validate_production(secret, hosts, path)
            (path / 'demo-access.json').write_text('{}')
            with self.assertRaisesRegex(RuntimeError, 'demo'):
                validate_production(valid, ['papers.example.org'], path)

    def test_remote_postgres_requires_certificate_verification(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            'PAPER_HOSTS': 'papers.example.org', 'PAPER_RUNTIME': folder,
            'PGHOST': 'db.example.org', 'PGSSLMODE': 'require'}, clear=True):
            secret = 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP'
            with self.assertRaisesRegex(RuntimeError, 'verify-full'):
                validate_production(secret, ['papers.example.org'], Path(folder))
            os.environ['PGSSLMODE'] = 'verify-full'
            validate_production(secret, ['papers.example.org'], Path(folder))

    def test_private_config_is_authoritative_and_never_executes_text(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            path.write_text(json.dumps({'PAPER_PRODUCTION': 'true', 'PGDATABASE': 'production'})); path.chmod(0o600)
            with patch.dict(os.environ, {'PAPER_CONFIG_FILE': str(path), 'PAPER_PRODUCTION': '0', 'PGPASSWORD': 'ambient'}, clear=True):
                load_config()
                self.assertTrue(flag('PAPER_PRODUCTION'))
                self.assertNotIn('PGPASSWORD', os.environ)
            path.chmod(0o644)
            with patch.dict(os.environ, {'PAPER_CONFIG_FILE': str(path)}), self.assertRaises(RuntimeError): load_config()
            path.chmod(0o600); path.write_text('{"PATH":"/tmp/attacker"}')
            with patch.dict(os.environ, {'PAPER_CONFIG_FILE': str(path)}), self.assertRaises(RuntimeError): load_config()
            link = Path(folder) / 'link'; link.symlink_to(path)
            with patch.dict(os.environ, {'PAPER_CONFIG_FILE': str(link)}), self.assertRaises(RuntimeError): load_config()


if __name__ == '__main__': unittest.main()
