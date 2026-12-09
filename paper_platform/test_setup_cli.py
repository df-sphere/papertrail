"""Isolated setup/launcher contracts; never provision the host or read real credentials."""
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import setup_cli as cli
from deploy.release import DeploymentError
from runtime_lock import RuntimeLock, RuntimeInUse


class SetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='papertrail setup ')
        self.addCleanup(temporary.cleanup)
        self.app = Path(temporary.name) / 'paper_platform'
        self.app.mkdir()
        self.state_path = self.app / '.runtime/launcher/installation.json'
        self.config_path = self.state_path.with_name('local.json')
        self.journal = self.state_path.with_name('installing.json')
        for name, value in [('APP', self.app), ('STATE', self.state_path), ('LOCAL_CONFIG', self.config_path), ('JOURNAL', self.journal)]:
            mock = patch.object(cli, name, value); mock.start(); self.addCleanup(mock.stop)
        self.release = {'version': '0.28.0', 'upgrade_from': {'min': '0.27.0', 'max_exclusive': '0.29.0'}}
        (self.app / 'release.json').write_text(json.dumps(self.release))
        (self.app / 'frontend/dist').mkdir(parents=True)
        (self.app / '.venv/bin').mkdir(parents=True)
        (self.app / '.venv/bin/python').touch()
        for name in ('config', 'workspace/migrations', 'deploy', 'frontend/src'):
            (self.app / name).mkdir(parents=True, exist_ok=True)
        (self.app / 'workspace/migrations/0001_initial.py').write_text('initial')

    def args(self, *args):
        return cli.parser().parse_args(list(args))

    def local_state(self, version='0.27.1'):
        identity, migrations = cli.source_identity()
        return {'format': 1, 'mode': 'local', 'version': version, 'source_digest': identity,
                'migrations': migrations, 'config': str(self.config_path), 'port': 8766,
                'bundle': str(self.app / 'previous.tar.gz')}

    def mocks(self):
        for name in ('prerequisites', 'local_manage', 'execute', 'build_bundle', 'node_environment'):
            item = patch.object(cli, name)
            mock = item.start(); self.addCleanup(item.stop)
            setattr(self, name, mock)
        self.node_environment.return_value = dict(os.environ)

    def test_fresh_local_install_has_private_root_bootstrap_and_no_demo(self):
        self.mocks()
        cli.install_local(self.args('install', '--mode', 'local'), None)
        state = json.loads(self.state_path.read_text())
        config = json.loads(self.config_path.read_text())
        self.assertEqual(state['mode'], 'local')
        self.assertEqual(config['PAPER_DEMO_LOGIN'], '0')
        self.assertGreaterEqual(len(config['PAPER_SECRET_KEY']), 50)
        self.assertEqual(self.config_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state_path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.journal.exists())
        self.assertEqual([c.args for c in self.local_manage.call_args_list],
                         [('migrate', '--noinput'), ('bootstrap_root',), ('check_installation', '--latex')])
        self.assertNotIn('seed_demo', str(self.execute.call_args_list))

    def test_same_release_reinstall_verifies_without_password_or_dependency_changes(self):
        self.mocks()
        state = self.local_state('0.28.0')
        cli.install_local(self.args('install'), state)
        self.local_manage.assert_called_once_with('check_installation', '--latex')
        self.execute.assert_not_called()

    def test_upgrade_validation_rejects_downgrade_changed_version_or_migration(self):
        identity, migrations = cli.source_identity()
        for state, phrase in [(self.local_state('0.29.0'), 'Downgrade'),
                              ({**self.local_state('0.28.0'), 'source_digest': 'different'}, 'different source'),
                              (self.local_state('0.26.0'), 'intermediate'),
                              ({**self.local_state(), 'migrations': {'missing.py': 'bad'}}, 'migrations')]:
            with self.subTest(phrase=phrase), self.assertRaisesRegex(DeploymentError, phrase):
                cli.check_upgrade(state, self.release, identity, migrations)

    def test_failure_blocks_start_and_retry_keeps_original_backup(self):
        self.mocks()
        runtime = self.app / '.runtime/preview'; runtime.mkdir(parents=True)
        (runtime / 'accounts.sqlite3').write_text('fixture')
        with patch.object(cli, 'local_backup', return_value='original-backup') as backup:
            self.local_manage.side_effect = DeploymentError('migration failure')
            with self.assertRaisesRegex(DeploymentError, 'migration failure'):
                cli.install_local(self.args('install'), None)
            self.assertTrue(self.journal.exists())
            with self.assertRaisesRegex(DeploymentError, 'incomplete'):
                cli.run_site(self.args('run', '--skip-email'))
            self.local_manage.side_effect = None
            cli.install_local(self.args('install'), None)
            backup.assert_called_once()
        self.assertEqual(json.loads(self.state_path.read_text())['backup'], 'original-backup')

    def test_interrupted_install_refuses_different_source(self):
        cli.atomic_json(self.journal, {'version': '0.28.0', 'source_digest': 'old', 'backup': None})
        with self.assertRaisesRegex(DeploymentError, 'exact source'):
            cli.install_local(self.args('install'), None)

    def test_active_runtime_refuses_install_before_changes(self):
        with RuntimeLock(self.app / '.runtime/preview/service.lock'), patch.object(cli, 'prerequisites') as dependencies:
            with self.assertRaises(RuntimeInUse):
                cli.install_local(self.args('install'), None)
            dependencies.assert_not_called()
        self.assertFalse(self.journal.exists())

    def test_noninteractive_first_install_requires_mode(self):
        with patch('sys.stdin', io.StringIO()), self.assertRaisesRegex(DeploymentError, 'terminal'):
            cli.install(self.args('install'))

    def test_existing_mode_and_port_preserved(self):
        state = self.local_state(); state['port'] = 8770
        cli.atomic_json(self.state_path, state)
        with patch.object(cli, 'install_local') as install:
            cli.install(self.args('install'))
            self.assertEqual(install.call_args.args[0].port, 8770)
        with self.assertRaisesRegex(DeploymentError, 'another installation mode'):
            cli.install(self.args('install', '--mode', 'https'))

    def test_private_state_and_moved_config_are_checked(self):
        cli.atomic_json(self.state_path, self.local_state())
        self.state_path.chmod(0o644)
        with self.assertRaisesRegex(DeploymentError, '0600'): cli.read_state()
        cli.atomic_json(self.state_path, {**self.local_state(), 'config': '/another/checkout'})
        with self.assertRaisesRegex(DeploymentError, 'moved'): cli.read_state()

    def test_missing_system_packages_are_reported_without_install_when_disabled(self):
        with patch('platform.system', return_value='Linux'), patch('platform.machine', return_value='x86_64'), \
             patch.object(cli, 'distro', return_value=('debian', '12')), \
             patch.object(cli.shutil, 'which', return_value=None), \
             patch.object(cli, 'administrator') as admin:
            with self.assertRaisesRegex(DeploymentError, 'Missing system prerequisites'):
                cli.prerequisites('local', True)
            admin.assert_not_called()

    def test_public_host_and_mode_validation_before_system_mutation(self):
        with patch.object(cli, 'prerequisites') as dependencies:
            with self.assertRaises(DeploymentError):
                cli.install_https(self.args('install', '--mode', 'https', '--domain', 'https://wrong/'), None)
            dependencies.assert_not_called()

    def test_new_caddy_default_is_masked_during_install_and_disabled_for_boot(self):
        installed = {'caddy': False}
        def which(name):
            return None if name == 'caddy' and not installed['caddy'] else '/usr/bin/' + name
        def admin(args):
            if args[:2] == ['apt-get', 'install']:
                installed['caddy'] = True
        with patch.object(cli, 'distro', return_value=('debian', '12')), patch('platform.system', return_value='Linux'), \
             patch('platform.machine', return_value='x86_64'), patch.object(cli.shutil, 'which', side_effect=which), \
             patch.object(cli.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='not-found\n')), \
             patch.object(cli, 'administrator', side_effect=admin) as administrator:
            cli.prerequisites('https')
            commands = [call.args[0] for call in administrator.call_args_list]
            self.assertLess(commands.index(['systemctl', 'mask', '--runtime', 'caddy.service']),
                            next(i for i,c in enumerate(commands) if c[:2] == ['apt-get', 'install']))
            self.assertIn(['systemctl', 'unmask', '--runtime', 'caddy.service'], commands)
            self.assertIn(['systemctl', 'disable', '--now', 'caddy.service'], commands)

    def test_existing_caddy_is_never_stopped_by_prerequisite_setup(self):
        with patch.object(cli, 'distro', return_value=('debian', '12')), patch('platform.system', return_value='Linux'), \
             patch('platform.machine', return_value='x86_64'), patch.object(cli.shutil, 'which', return_value='/usr/bin/tool'), \
             patch.object(cli.subprocess, 'run', return_value=SimpleNamespace(returncode=0)), \
             patch.object(cli, 'administrator') as administrator:
            cli.prerequisites('https')
            administrator.assert_called_once_with(['systemctl', 'enable', '--now', 'postgresql'])

    def test_node_checksum_failure_never_extracts_or_uses_download(self):
        entry = '0' * 64 + '  node-v22.99.0-linux-x64.tar.xz\n'
        with patch.object(cli, 'usable_node', return_value=False), \
             patch.object(cli, 'urlopen', side_effect=[io.BytesIO(entry.encode()), io.BytesIO(b'corrupt')]), \
             patch.object(cli.tarfile, 'open') as unpack:
            with self.assertRaisesRegex(DeploymentError, 'checksum mismatch'):
                cli.node_environment()
            unpack.assert_not_called()

    def test_https_email_and_actions_use_managed_service(self):
        cli.atomic_json(self.state_path, {'format': 1, 'mode': 'https', 'domain': 'papers.example.org'})
        manager = self.app / 'managed.py'; manager.touch()
        with patch.object(cli, 'SYSTEM_MANAGER', manager), patch.object(cli, 'backend_command') as backend, \
             patch.object(cli, 'email_setup', return_value=True):
            cli.run_site(self.args('run', '--configure-email'))
            self.assertEqual([c.args[1] for c in backend.call_args_list], ['stop', 'start'])

    def test_local_backup_retains_data_configuration_and_matching_release(self):
        runtime = self.app / '.runtime/preview'; runtime.mkdir(parents=True)
        (runtime / 'accounts.sqlite3').write_bytes(b'fixture-database')
        (runtime / 'service.lock').write_text('not needed in snapshot')
        state = self.local_state()
        Path(state['bundle']).write_bytes(b'fixture-release')
        archive = self.app / 'previous-source.tar.gz'; archive.write_bytes(b'fixture-source')
        state.update(source_archive=str(archive), source_archive_checksum=cli.digest(archive.read_bytes()))
        cli.atomic_json(self.state_path, state)
        cli.atomic_json(self.config_path, {'PAPER_SECRET_KEY': 'private-fixture'})
        with patch.object(cli, 'inspect_bundle'):
            backup = Path(cli.local_backup(runtime, state))
        self.assertEqual((backup / 'runtime/accounts.sqlite3').read_bytes(), b'fixture-database')
        self.assertFalse((backup / 'runtime/service.lock').exists())
        self.assertEqual((backup / 'release.tar.gz').read_bytes(), b'fixture-release')
        self.assertEqual((backup / 'source.tar.gz').read_bytes(), b'fixture-source')
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)

    def test_https_delegates_to_existing_versioned_installer(self):
        self.mocks()
        with patch.object(cli, 'inspect_bundle'), patch.object(cli, 'system_python', return_value='/usr/bin/python3.11'), patch.object(cli, 'administrator') as admin:
            cli.install_https(self.args('install', '--mode', 'https', '--domain', 'papers.example.org'), None)
            command = [str(x) for x in admin.call_args.args[0]]
            self.assertIn('install', command); self.assertIn('--bundle', command)
            self.assertEqual(command[command.index('--domain')+1], 'papers.example.org')
            self.assertEqual(command[-4:], ['--port', '8765', '--proxy', 'managed'])
        self.assertEqual(cli.read_state()['mode'], 'https')

    def test_bare_start_restart_status_and_stop_dispatch(self):
        with patch.object(cli, 'execute') as execute, patch.object(cli, 'email_setup', return_value=False):
            cli.run_site(self.args('run'))
            self.assertEqual(execute.call_args.args[0][-1], '--start')
            execute.reset_mock()
            cli.run_site(self.args('run', '--restart'))
            self.assertEqual([c.args[0][-1] for c in execute.call_args_list], ['--stop', '--start'])
            for name in ('stop', 'status'):
                cli.run_site(self.args('run', '--' + name))
                self.assertEqual(execute.call_args.args[0][-1], '--' + name)

    def test_version_mismatch_and_partial_install_never_launch(self):
        cli.atomic_json(self.state_path, self.local_state('0.27.1'))
        with patch.object(cli, 'execute') as execute:
            with self.assertRaisesRegex(DeploymentError, 'Source differs'):
                cli.run_site(self.args('run', '--skip-email'))
            execute.assert_not_called()
            cli.run_site(self.args('run', '--stop'))  # Recovery remains available.

    def test_source_recovery_archive_excludes_runtime_secrets_and_keeps_entrypoints(self):
        import tarfile
        for name in ('install.sh', 'run.sh'):
            (self.app.parent / name).write_text('#!/bin/sh\n')
        (self.app / 'setup_cli.py').write_text('source fixture')
        secret = self.app / '.runtime/private/token.txt'; secret.parent.mkdir(parents=True)
        secret.write_text('secret fixture')
        path = self.app / '.runtime/releases/source.tar.gz'
        cli.save_source_archive(path)
        cli.save_source_archive(path)
        with tarfile.open(path) as archive:
            self.assertIn('run.sh', archive.getnames())
            self.assertIn('paper_platform/setup_cli.py', archive.getnames())
            self.assertFalse(any('.runtime' in name for name in archive.getnames()))
        (self.app / 'setup_cli.py').write_text('changed')
        with self.assertRaisesRegex(DeploymentError, 'differs'):
            cli.save_source_archive(path)

    def test_source_symlink_is_refused_before_reading_target(self):
        private = self.app / '.runtime/private'; private.mkdir(parents=True)
        (private / 'key').write_text('private fixture')
        (self.app / 'workspace/unsafe.py').symlink_to(private / 'key')
        with self.assertRaisesRegex(DeploymentError, 'symbolic'):
            cli.source_identity()

    def test_bad_flag_combinations_do_not_change_email(self):
        for args in [('--configure-email', '--skip-email'), ('--stop', '--configure-email'), ('--email-key-stdin',)]:
            with self.subTest(args=args), patch.object(cli, 'email_setup') as setup:
                with self.assertRaises(DeploymentError): cli.run_site(self.args('run', *args))
                setup.assert_not_called()

    def test_email_noninteractive_and_skip_do_not_read_config_or_prompt(self):
        with patch('sys.stdin', io.StringIO()), patch.object(cli, 'backend_command') as backend:
            self.assertFalse(cli.email_setup(self.args('run'), None))
            self.assertFalse(cli.email_setup(self.args('run', '--skip-email'), None))
            backend.assert_not_called()

    def test_email_optional_skip_and_existing_settings(self):
        with patch('sys.stdin.isatty', return_value=True), patch.object(cli, 'backend_command', return_value='{"configured":false}') as backend, \
             patch('builtins.input', return_value=''):
            self.assertFalse(cli.email_setup(self.args('run'), None))
            backend.assert_called_once_with(None, 'configure_email', '--status', capture=True)
        with patch('sys.stdin.isatty', return_value=True), patch.object(cli, 'backend_command', return_value='{"configured":true}'), patch('builtins.input') as prompt:
            self.assertFalse(cli.email_setup(self.args('run'), None))
            prompt.assert_not_called()

    def test_email_pipe_never_places_key_in_arguments(self):
        args = self.args('run', '--email-from', 'notify@example.org', '--email-key-stdin')
        with patch('sys.stdin', io.StringIO('private-fixture-key\n')), patch.object(cli, 'backend_command', return_value='{"configured":false}') as backend:
            self.assertTrue(cli.email_setup(args, None))
            self.assertNotIn('private-fixture-key', str(backend.call_args.args))
            self.assertEqual(backend.call_args.kwargs['input'], 'private-fixture-key\n')
            self.assertIn('http://127.0.0.1:8766', backend.call_args.args)

    def test_email_blank_key_preserves_configuration(self):
        args = self.args('run', '--email-from', 'notify@example.org', '--email-url', 'https://papers.example.org')
        with patch('getpass.getpass', return_value=''), patch.object(cli, 'backend_command', return_value='{"configured":true}') as backend:
            self.assertFalse(cli.email_setup(args, None))
            self.assertEqual(backend.call_count, 1)

    def test_https_email_url_cannot_silently_override_managed_hostname(self):
        args = self.args('run', '--email-from', 'notify@example.org', '--email-url', 'https://wrong.example.org')
        with patch('getpass.getpass') as prompt, patch.object(cli, 'backend_command', return_value='{"configured":true}'):
            with self.assertRaisesRegex(DeploymentError, 'installed website URL'):
                cli.email_setup(args, {'mode': 'https', 'domain': 'papers.example.org'})
            prompt.assert_not_called()

    def test_email_never_falls_back_to_echoed_password(self):
        def unsafe(*args):
            import warnings, getpass
            warnings.warn('no terminal', getpass.GetPassWarning)
        args = self.args('run', '--email-from', 'notify@example.org', '--email-url', 'https://papers.example.org')
        with patch('getpass.getpass', side_effect=unsafe), patch.object(cli, 'backend_command', return_value='{"configured":false}') as backend:
            with self.assertRaisesRegex(DeploymentError, 'private terminal'): cli.email_setup(args, None)
            self.assertEqual(backend.call_count, 1)

    def test_saved_email_restarts_own_managed_service(self):
        with patch.object(cli, 'execute') as execute, patch.object(cli, 'email_setup', return_value=True):
            cli.run_site(self.args('run', '--configure-email'))
            self.assertEqual([c.args[0][-1] for c in execute.call_args_list], ['--stop', '--start'])

    def test_help_lists_all_parser_options_without_python_dependencies(self):
        root = Path(__file__).resolve().parent.parent
        for action in ('install', 'run'):
            result = subprocess.run([root / (action + '.sh'), '--help'], cwd='/tmp', capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            subparser = cli.parser()._subparsers._group_actions[0].choices[action]
            for option in subparser._option_string_actions:
                self.assertIn(option, result.stdout)


if __name__ == '__main__':
    unittest.main()
