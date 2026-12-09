"""Port lifecycle and platform provisioning; no host package/service mutations."""
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import setup_cli as cli
from deploy import manage, network, platforms, templates
from deploy.release import DeploymentError
from runtime_lock import RuntimeInUse, RuntimeLock


class NetworkTests(unittest.TestCase):
    def test_system_python_selects_newer_usr_bin_without_shell_path(self):
        with patch.object(platforms.Path, 'is_file', side_effect=lambda: True), \
             patch.object(platforms.subprocess, 'run', side_effect=[SimpleNamespace(returncode=1), SimpleNamespace(returncode=1), SimpleNamespace(returncode=0)]) as run:
            self.assertEqual(platforms.system_python(), '/usr/bin/python3.11')
        self.assertTrue(all(c.args[0][0].startswith('/usr/bin/') and '-I' in c.args[0] for c in run.call_args_list))

    def test_external_unit_generation_leaves_existing_caddy_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'Caddyfile').write_text('existing site')
            (root/'papertrail-proxy.service').write_text('existing proxy')
            with patch.object(manage,'CONFIG',root), patch.object(manage,'UNITS',root), \
                 patch.object(manage,'WRAPPER',root/'papertrail'), patch.object(manage,'run') as run:
                manage.write_units('papers.example.org',{'port':8770,'proxy':'external'})
            self.assertEqual((root/'Caddyfile').read_text(),'existing site')
            self.assertEqual((root/'papertrail-proxy.service').read_text(),'existing proxy')
            self.assertIn('serve.py 8770',(root/'papertrail.service').read_text())
            self.assertIn('127.0.0.1:8770',(root/'proxy-snippet.nginx').read_text())
            self.assertIn('/current/.venv/bin/python',(root/'papertrail').read_text())
            run.assert_called_once_with(['systemctl','daemon-reload'])

    def test_defaults_and_invalid_ports(self):
        self.assertEqual(network.network_settings(), {'port': 8765, 'proxy': 'managed'})
        for value in (0, 443, 65536, 'invalid', True):
            with self.subTest(value=value), self.assertRaises(DeploymentError): network.port_number(value)

    def test_occupied_listener_is_preserved(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen()
            with self.assertRaisesRegex(DeploymentError, 'no process was stopped'):
                network.check_port(listener.getsockname()[1])
            self.assertNotEqual(listener.fileno(), -1)

    def test_proxy_routes_have_matching_port_and_trusted_headers(self):
        self.assertIn('serve.py 8770', templates.application_unit(8770))
        for text in (templates.caddyfile('papers.example.org', 8770), templates.nginx_snippet('papers.example.org', 8770)):
            self.assertIn('127.0.0.1:8770', text)
            self.assertIn('Host papers.example.org', text)
            self.assertIn('X-Forwarded-Proto', text)
        self.assertNotIn('admin off', templates.caddyfile('papers.example.org', 8770, standalone=False))

    def test_busy_public_port_recommends_existing_proxy(self):
        with patch.object(network, 'check_port', side_effect=DeploymentError('occupied')):
            with self.assertRaisesRegex(DeploymentError, '--proxy external'): network.public_ports()


class LocalPorts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='papertrail-port-')
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name)/'paper_platform'; self.app.mkdir()
        for key, value in {'APP': self.app, 'STATE': self.app/'.runtime/launcher/installation.json',
                           'LOCAL_CONFIG': self.app/'.runtime/launcher/local.json',
                           'JOURNAL': self.app/'.runtime/launcher/installing.json'}.items():
            mock = patch.object(cli, key, value); mock.start(); self.addCleanup(mock.stop)
        self.state = {'format': 1, 'mode': 'local', 'port': 8766, 'version': '0.30.0', 'config': str(cli.LOCAL_CONFIG)}
        cli.atomic_json(cli.STATE, self.state)
        self.journal = cli.STATE.with_name('port-change.json')

    def test_interactive_installer_prompts_for_port_in_both_modes(self):
        cli.STATE.unlink()
        with patch('sys.stdin.isatty', return_value=True), patch.object(cli, 'ask', return_value='8770') as ask, \
             patch.object(cli, 'check_port'), patch.object(cli, 'install_local') as local, patch.object(cli, 'install_https') as https:
            for mode, target in [('local', local), ('https', https)]:
                cli.install(cli.parser().parse_args(['install', '--mode', mode]))
                self.assertEqual(target.call_args.args[0].port, 8770)
                self.assertIn('application port', ask.call_args.args[0])

    def test_invalid_interactive_port_is_reported_without_traceback(self):
        cli.STATE.unlink()
        with patch('sys.stdin.isatty', return_value=True), patch.object(cli,'ask',return_value='443'), \
             patch('sys.stderr',new_callable=io.StringIO) as stderr, patch.object(cli,'install_local') as install:
            self.assertEqual(cli.main(['install','--mode','local']),1)
            self.assertIn('1024 and 65535',stderr.getvalue())
            install.assert_not_called()

    def test_installer_retains_interrupted_port_and_rejects_changed_target(self):
        cli.STATE.unlink(); cli.atomic_json(cli.JOURNAL, {'port': 8771})
        with patch('sys.stdin', io.StringIO()), patch.object(cli, 'check_port'), patch.object(cli, 'install_local') as install:
            cli.install(cli.parser().parse_args(['install', '--mode', 'local']))
            self.assertEqual(install.call_args.args[0].port, 8771)
            with self.assertRaisesRegex(DeploymentError, 'port 8771'):
                cli.install(cli.parser().parse_args(['install', '--mode', 'local', '--port', '8772']))

    def test_stopped_site_changes_port_without_starting(self):
        with patch.object(cli, 'local_running', return_value=False), patch.object(cli, 'check_port'), patch.object(cli, 'execute') as execute:
            cli.set_local_port(self.state, 8770)
        execute.assert_not_called()
        self.assertEqual(cli.read_state()['port'], 8770)
        self.assertFalse(self.journal.exists())

    def test_live_site_restarts_with_new_port_and_preserves_other_state(self):
        with patch.object(cli, 'local_running', return_value=True), patch.object(cli, 'check_port'), patch.object(cli, 'execute') as execute:
            cli.set_local_port(self.state, 8770)
        self.assertEqual([(c.args[0][-1], c.kwargs['env']['PAPER_PORT']) for c in execute.call_args_list], [('--stop','8766'), ('--start','8770')])
        self.assertEqual(cli.read_state(), {**self.state, 'port': 8770})

    def test_occupied_target_never_stops_service(self):
        with patch.object(cli, 'local_running', return_value=True), patch.object(cli, 'check_port', side_effect=DeploymentError('occupied')), patch.object(cli, 'execute') as execute:
            with self.assertRaisesRegex(DeploymentError, 'occupied'): cli.set_local_port(self.state, 8770)
        execute.assert_not_called(); self.assertFalse(self.journal.exists())

    def test_failed_new_start_restores_port_and_service(self):
        with patch.object(cli, 'local_running', return_value=True), patch.object(cli, 'check_port'), \
             patch.object(cli, 'execute', side_effect=[None, DeploymentError('start failed'), None, None]) as execute:
            with self.assertRaisesRegex(DeploymentError, 'start failed'): cli.set_local_port(self.state, 8770)
        self.assertEqual(cli.read_state(), self.state)
        self.assertEqual(execute.call_args.kwargs['env']['PAPER_PORT'], '8766')
        self.assertFalse(self.journal.exists())

    def test_failed_recovery_retains_journal_and_can_resume(self):
        with patch.object(cli, 'local_running', return_value=True), patch.object(cli, 'check_port'), \
             patch.object(cli, 'execute', side_effect=DeploymentError('interrupted')):
            with self.assertRaises(DeploymentError): cli.set_local_port(self.state, 8770)
        self.assertTrue(self.journal.exists())
        with self.assertRaisesRegex(DeploymentError, '8770'): cli.set_local_port(self.state, 8771)
        with patch.object(cli, 'local_running', return_value=False), patch.object(cli, 'check_port'), patch.object(cli, 'execute'):
            cli.set_local_port(self.state, 8770)
        self.assertEqual(cli.read_state()['port'], 8770); self.assertFalse(self.journal.exists())

    def test_remote_runtime_is_never_stopped(self):
        runtime = self.app/'.runtime/preview'
        with RuntimeLock(runtime/'service.lock'), patch.object(cli.socket, 'getfqdn', return_value='another-host'), \
             patch.object(cli.subprocess, 'run', return_value=SimpleNamespace(returncode=1)), patch.object(cli, 'execute') as execute:
            with self.assertRaises(RuntimeInUse): cli.set_local_port(self.state, 8770)
            execute.assert_not_called()

    def test_launcher_dispatch_and_native_authority(self):
        with patch.object(cli, 'set_port') as change:
            cli.run_site(cli.parser().parse_args(['run','--set-port','8770']))
            self.assertEqual(change.call_args.args[0].set_port, 8770)
        record = {'installation': {'version':'0.30.0', 'domain':'papers.example.org', 'port':8774, 'proxy':'external'}}
        with patch.object(cli, 'backend_command', return_value=json.dumps(record)):
            result = cli.sync_https_state({'format':1, 'mode':'https'})
            self.assertEqual(result['port'],8774); self.assertEqual(result['proxy'],'external')


class NativePorts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        mock = patch.object(manage, 'PREFIX', Path(temp.name)); mock.start(); self.addCleanup(mock.stop)
        self.state = {'domain':'papers.example.org','version':'0.30.0','port':8765,'proxy':'managed'}
        manage.atomic_json(manage.PREFIX/'installation.json',self.state)
        self.mocks = {}
        for name in ('running','stopped','check_port','security_checks','write_units','wait_ready','service'):
            mock = patch.object(manage,name); self.mocks[name] = mock.start(); self.addCleanup(mock.stop)
        self.mocks['running'].return_value = True

    def test_managed_proxy_and_readiness_follow_port(self):
        manage.change_port(self.state,8770)
        self.mocks['wait_ready'].assert_called_once_with('papers.example.org','0.30.0',8770)
        self.mocks['service'].assert_any_call('try-restart','papertrail-proxy')
        self.assertEqual(manage.read_json(manage.PREFIX/'installation.json')['port'],8770)

    def test_external_proxy_is_not_restarted(self):
        manage.change_port({**self.state,'proxy':'external'},8770)
        self.assertFalse(any(len(c.args)>1 for c in self.mocks['service'].call_args_list))

    def test_busy_port_never_stops_current_service(self):
        self.mocks['check_port'].side_effect = DeploymentError('busy')
        with self.assertRaisesRegex(DeploymentError,'busy'): manage.change_port(self.state,8770)
        self.mocks['stopped'].assert_not_called()

    def test_failure_rolls_back_and_interruption_resumes(self):
        self.mocks['wait_ready'].side_effect = [DeploymentError('new port failed'),None]
        with self.assertRaises(DeploymentError): manage.change_port(self.state,8770)
        self.assertEqual(manage.read_json(manage.PREFIX/'installation.json'),self.state)
        self.assertFalse((manage.PREFIX/'operation.json').exists())
        pending = {'kind':'port','target':8770,'original':self.state,'was_running':True}
        self.mocks['wait_ready'].side_effect = None
        manage.change_port(self.state,8770,pending)
        self.assertEqual(manage.read_json(manage.PREFIX/'installation.json')['port'],8770)

    def test_stopped_service_is_kept_stopped(self):
        self.mocks['running'].return_value = False
        manage.change_port({**self.state,'proxy':'external'},8770)
        self.mocks['service'].assert_not_called(); self.mocks['wait_ready'].assert_not_called()


class RhelSetup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)/'data'
        self.calls=[]
        self.installed=False
        def command(args, **kwargs):
            self.calls.append(args)
            return SimpleNamespace(returncode=(0 if self.installed else 1) if args[0]=='rpm' else 0,
                                   stdout='16.8' if args[0]=='rpm' else '',stderr='')
        for name,value in [('POSTGRES_DATA',self.data)]:
            mock=patch.object(platforms,name,value);mock.start();self.addCleanup(mock.stop)
        for name,kwargs in [('operating_system',{'return_value':('rhel','9.6')}),
                            ('system_python',{'return_value':'/usr/bin/python3.11'}),('command',{'side_effect':command})]:
            mock=patch.object(platforms,name,**kwargs);mock.start();self.addCleanup(mock.stop)
        mock=patch.object(platforms.shutil,'which',side_effect=lambda name: None if name=='caddy' else '/usr/bin/'+name)
        mock.start();self.addCleanup(mock.stop)

    def test_supported_os_keeps_existing_targets(self):
        for value in [('rhel','9.6'),('rhel','9'),('debian','12'),('debian','13'),('ubuntu','24.04')]:
            self.assertTrue(platforms.supported_os(value))
        for value in [('rhel','8.10'),('rhel','10'),('rhel','90'),('ubuntu','22.04')]:
            self.assertFalse(platforms.supported_os(value))

    def test_fresh_rhel_provisions_appstream_and_official_caddy(self):
        platforms.prepare_rhel('https')
        self.assertIn(['dnf','module','install','-y','postgresql:16/server'],self.calls)
        self.assertIn(['postgresql-setup','--initdb'],self.calls)
        self.assertIn(['dnf','copr','enable','-y','@caddy/caddy'],self.calls)
        self.assertFalse(any('caddy.service' in c for c in self.calls))

    def test_existing_database_and_external_proxy_are_preserved(self):
        self.installed=True;self.data.mkdir();(self.data/'PG_VERSION').write_text('16')
        platforms.prepare_rhel('https','external',True)
        self.assertFalse(any(c[0] in ('dnf','postgresql-setup') or 'caddy' in c for c in self.calls))

    def test_mismatched_data_and_nonempty_unmanaged_cluster_refused(self):
        self.data.mkdir();(self.data/'file').write_text('database fixture')
        with self.assertRaisesRegex(DeploymentError,'Existing PostgreSQL data'): platforms.prepare_rhel('https','external')
        self.assertNotIn(['postgresql-setup','--initdb'],self.calls)
        self.installed=True;(self.data/'PG_VERSION').write_text('15')
        with self.assertRaisesRegex(DeploymentError,'versions differ'): platforms.prepare_rhel('https','external')
        self.assertNotIn(['systemctl','enable','--now','postgresql'],self.calls)

    def test_unsupported_existing_postgres_stream_is_not_changed(self):
        with patch.object(platforms,'command',return_value=SimpleNamespace(returncode=0,stdout='13.22')) as command:
            with self.assertRaisesRegex(DeploymentError,'will not switch'): platforms.prepare_rhel('https','external')
        self.assertEqual(command.call_count,1)

    def test_no_packages_missing_dependency_fails_without_system_changes(self):
        with self.assertRaisesRegex(DeploymentError,'Missing RHEL prerequisites'): platforms.prepare_rhel('https',no_packages=True)
        self.assertEqual(self.calls,[])

    def test_equipped_local_rhel_needs_no_sudo_or_system_python(self):
        with patch.object(cli,'distro',return_value=('rhel','9.6')), patch.object(cli,'administrator') as admin, \
             patch.object(cli.subprocess,'run',return_value=SimpleNamespace(returncode=0)):
            cli.prerequisites('local',True)
        admin.assert_not_called()


if __name__ == '__main__': unittest.main()
