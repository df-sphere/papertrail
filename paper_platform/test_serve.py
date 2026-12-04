"""Supervisor lifecycle checks without starting a real service or worker."""
import signal
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from serve import main, supervise


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.web = Mock(pid=101); self.worker = Mock(pid=102)
        self.web.poll.return_value = None
        self.worker.poll.return_value = None

    def test_worker_failure_stops_web_and_restores_handlers(self):
        self.worker.poll.return_value = 3
        with patch('serve.subprocess.Popen', side_effect=[self.web, self.worker]), patch('serve.os.killpg') as kill, patch('serve.signal.signal') as handlers:
            self.assertEqual(supervise([['web'], ['worker']]), 3)
            self.assertEqual(kill.call_count, 2)
            self.assertEqual(handlers.call_count, 6)
            self.web.wait.assert_called_once()

    def test_shutdown_signal_stops_both_process_groups(self):
        registered = {}
        def register(kind, callback):
            registered[kind] = callback
            return signal.SIG_DFL
        with patch('serve.subprocess.Popen', side_effect=[self.web, self.worker]), patch('serve.os.killpg') as kill, patch('serve.signal.signal', side_effect=register), patch('serve.time.sleep', side_effect=lambda _: registered[signal.SIGTERM]()):
            self.assertEqual(supervise([['web'], ['worker']]), 0)
            self.assertEqual(kill.call_count, 2)

    def test_spawn_failure_cleans_up_already_started_child(self):
        with patch('serve.subprocess.Popen', side_effect=[self.web, OSError('cannot start')]), patch('serve.os.killpg') as kill, patch('serve.signal.signal'):
            with self.assertRaises(OSError): supervise([['web'], ['worker']])
            kill.assert_called_once_with(101, signal.SIGTERM)

    def test_email_worker_failure_stops_all_three_process_groups(self):
        email = Mock(pid=103)
        email.poll.return_value = 2
        with patch('serve.subprocess.Popen', side_effect=[self.web, self.worker, email]), patch('serve.os.killpg') as kill, patch('serve.signal.signal'):
            self.assertEqual(supervise([['web'], ['git'], ['email']]), 2)
            self.assertEqual(kill.call_count, 3)
            email.wait.assert_called_once()

    def test_unresponsive_process_is_killed_after_shutdown_deadline(self):
        self.web.poll.return_value = 1
        self.worker.wait.side_effect = [subprocess.TimeoutExpired('worker', 5), 0]
        with patch('serve.subprocess.Popen', side_effect=[self.web, self.worker]), patch('serve.os.killpg') as kill, patch('serve.signal.signal'):
            self.assertEqual(supervise([['web'], ['worker']]), 1)
            kill.assert_any_call(102, signal.SIGKILL)

    def test_private_config_selects_runtime_before_locks_and_child_start(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / 'config.json'
            runtime = root / 'data'
            config.write_text(json.dumps({'PAPER_RUNTIME': str(runtime)}))
            config.chmod(0o600)
            with patch.dict(os.environ, {'PAPER_CONFIG_FILE': str(config), 'PAPER_RUNTIME': '/wrong'}), \
                 patch('serve.os.chdir'), patch('serve.check_available') as check, \
                 patch('serve.RuntimeLock') as lock, patch('serve.supervise', return_value=0) as children:
                self.assertEqual(main(8765), 0)
                check.assert_called_once_with(runtime)
                lock.assert_called_once_with(runtime / 'service.lock', port=8765)
                self.assertEqual(os.environ['PAPER_RUNTIME'], str(runtime))
                self.assertIn('--forwarded-allow-ips', children.call_args.args[0][0])


if __name__ == '__main__':
    unittest.main()
