"""Runtime ownership tests with temporary files; no website or worker is launched."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runtime_lock import RuntimeLock, RuntimeInUse, check_available


class RuntimeOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='paper-runtime-lock-')
        self.addCleanup(self.temp.cleanup)
        self.runtime = Path(self.temp.name)

    def test_active_lock_records_owner_and_blocks_another_start(self):
        path = self.runtime / 'service.lock'
        with patch('runtime_lock.socket.getfqdn', return_value='other-login.example.org'):
            with RuntimeLock(path, port=8766):
                owner = json.loads(path.read_text())
                self.assertEqual(owner['host'], 'other-login.example.org')
                self.assertEqual(owner['port'], 8766)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                with self.assertRaisesRegex(RuntimeInUse, 'other-login.example.org'):
                    check_available(self.runtime)
                with self.assertRaises(RuntimeInUse):
                    with RuntimeLock(path): pass
                self.assertEqual(json.loads(path.read_text()), owner)
        check_available(self.runtime)

    def test_stale_metadata_does_not_block_and_inode_is_retained(self):
        path = self.runtime / 'service.lock'
        path.write_text(json.dumps({'host': 'old-host.example.org', 'pid': 123}))
        inode = path.stat().st_ino
        check_available(self.runtime)
        with RuntimeLock(path): pass
        self.assertEqual(path.stat().st_ino, inode)
        check_available(self.runtime)

    def test_legacy_worker_lock_is_detected_without_mutating_it(self):
        path = self.runtime / 'email-worker.lock'; path.touch()
        with path.open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(RuntimeInUse, 'shared runtime'):
                check_available(self.runtime)
            self.assertEqual(path.read_bytes(), b'')
        check_available(self.runtime)

    def test_failed_body_releases_lock(self):
        with self.assertRaises(RuntimeError):
            with RuntimeLock(self.runtime / 'service.lock'):
                raise RuntimeError('synthetic failure')
        check_available(self.runtime)

    def test_metadata_write_failure_releases_lock(self):
        with patch('runtime_lock.json.dump', side_effect=OSError('synthetic full disk')):
            with self.assertRaises(OSError):
                with RuntimeLock(self.runtime / 'service.lock'): pass
        check_available(self.runtime)

    def test_direct_serve_also_refuses_occupied_runtime_before_starting_children(self):
        with patch('runtime_lock.socket.getfqdn', return_value='active-host.example.org'):
            with RuntimeLock(self.runtime / 'service.lock'):
                result = subprocess.run([sys.executable, str(Path(__file__).with_name('serve.py')), '8766'],
                    env={**os.environ, 'PAPER_RUNTIME': str(self.runtime)}, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('active-host.example.org', result.stderr)
        self.assertNotIn('Started server process', result.stderr)
        self.assertFalse((self.runtime / 'accounts.sqlite3').exists())


if __name__ == '__main__':
    unittest.main()
