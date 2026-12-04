"""Isolated launcher lifecycle tests; never touch the real tmux server or port."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


LAUNCHER = Path(__file__).resolve().parent / "local-run.sh"


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="papertrail launcher ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "paper_platform").mkdir()
        shutil.copy2(LAUNCHER, self.root / "paper_platform/local-run.sh")
        guard = self.root / 'paper_platform/runtime_lock.py'
        guard.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LAUNCHER.parent / 'runtime_lock.py', guard)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.python = self.root / "paper_platform/.venv/bin/python"
        self.python.parent.mkdir(parents=True)
        self.dist = self.root / "paper_platform/frontend/dist/index.html"
        self.dist.parent.mkdir(parents=True)
        self.dist.write_text("preview")
        self.state = self.root / "state.json"
        self.set_state(active=False, starts=0, stops=0, ready=True, occupied=False,
                       hostname="login-test-2.example.test")
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
                    "LAUNCHER_TEST_STATE": str(self.state)}
        helper = f"#!{sys.executable} -S\n" + '''
import json, os, pathlib, sys
state_path = pathlib.Path(os.environ["LAUNCHER_TEST_STATE"])
state = json.loads(state_path.read_text())
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
if name == "tmux":
    if args[0] == "has-session":
        assert args[1:] == ["-t", "=papertrail-preview"]
        sys.exit(0 if state["active"] else 1)
    if args[0] == "new-session":
        assert not state["active"]
        assert args[1:4] == ["-d", "-s", "papertrail-preview"]
        state.update(active=True, starts=state["starts"] + 1, launch=args)
    elif args[0] == "kill-session":
        assert args[1:] == ["-t", "=papertrail-preview"]
        state.update(active=False, stops=state["stops"] + 1)
    else:
        sys.exit("Unexpected tmux command")
    state_path.write_text(json.dumps(state))
elif name == "curl":
    assert "--noproxy" in args and args[-1] == "http://127.0.0.1:8766/"
    state["polls"] = state.get("polls", 0) + 1
    state_path.write_text(json.dumps(state))
    ready = state["polls"] >= state["ready_after"] if "ready_after" in state else state["ready"]
    print("200" if ready else "503", end="")
elif name == "python":
    if args and args[0].endswith("runtime_lock.py"):
        assert args[1] in ("check", "wait")
        state.setdefault("guard_checks", []).append(args[1])
        state_path.write_text(json.dumps(state))
        if state.get("remote_owner"):
            sys.exit("Papertrail is already running on " + state["remote_owner"] + ". Run ./run.sh on that host. No other service was stopped.")
        sys.exit(0)
    assert args == ["-", "8766"]
    if state["occupied"]:
        sys.exit("Cannot use 127.0.0.1:8766: address already in use")
elif name == "sleep":
    pass
elif name == "hostname":
    print(state["hostname"])
'''
        for executable in [self.bin / "tmux", self.bin / "curl", self.bin / "sleep", self.bin / "hostname", self.python]:
            executable.write_text(helper)
            executable.chmod(0o755)

    def set_state(self, **changes):
        state = json.loads(self.state.read_text()) if self.state.exists() else {}
        state.update(changes)
        self.state.write_text(json.dumps(state))

    def get_state(self):
        return json.loads(self.state.read_text())

    def run_launcher(self, *args):
        return subprocess.run(["bash", str(self.root / "paper_platform/local-run.sh"), *args],
                              cwd="/tmp", env=self.env, capture_output=True,
                              text=True, timeout=45)

    def test_slow_start_is_not_stopped_at_the_old_readiness_deadline(self):
        self.set_state(ready=False, ready_after=25)
        result = self.run_launcher("-start")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("started in the background", result.stdout)
        state = self.get_state()
        self.assertEqual((state['starts'], state['stops'], state['polls']), (1, 0, 25))

    def test_start_from_another_directory_and_repeat(self):
        first = self.run_launcher("-start")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("started in the background", first.stdout)
        self.assertIn("ssh -N -o ExitOnForwardFailure=yes", first.stdout)
        self.assertIn("127.0.0.1:8766:127.0.0.1:8766", first.stdout)
        self.assertEqual(first.stdout.splitlines()[0], "Host: login-test-2.example.test")
        self.assertIn("@login-test-2.example.test", first.stdout)
        self.assertEqual(self.get_state()["launch"][4:6], ["-c", str(self.root)])
        log = self.root / "paper_platform/.runtime/launcher/preview.log"
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        second = self.run_launcher("-start")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already running", second.stdout)
        self.assertEqual(second.stdout.splitlines()[0], "Host: login-test-2.example.test")
        self.assertEqual(self.get_state()["starts"], 1)

    def test_stop_and_repeat_without_start_dependencies(self):
        self.set_state(active=True)
        self.python.unlink()
        (self.bin / "curl").unlink()
        first = self.run_launcher("-stop")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("Saved papers and accounts are retained", first.stdout)
        self.assertEqual(first.stdout.splitlines()[0], "Host: login-test-2.example.test")
        second = self.run_launcher("-stop")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already stopped", second.stdout)
        self.assertEqual(second.stdout.splitlines()[0], "Host: login-test-2.example.test")
        self.assertEqual(self.get_state()["stops"], 1)

    def test_busy_port_does_not_start_or_stop_a_service(self):
        self.set_state(occupied=True)
        result = self.run_launcher("-start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("address already in use", result.stderr)
        self.assertEqual(result.stdout.splitlines()[0], "Host: login-test-2.example.test")
        self.assertEqual((self.get_state()["starts"], self.get_state()["stops"]), (0, 0))

    def test_failed_start_cleans_up_new_session_and_reports_log(self):
        self.set_state(ready=False)
        result = self.run_launcher("-start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Preview startup failed. Log:", result.stderr)
        self.assertFalse(self.get_state()["active"])
        self.assertEqual(self.get_state()["stops"], 1)

    def test_unhealthy_existing_session_is_preserved(self):
        self.set_state(active=True, ready=False)
        result = self.run_launcher("-start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Inspect it with: tmux attach", result.stderr)
        self.assertTrue(self.get_state()["active"])
        self.assertEqual((self.get_state()["starts"], self.get_state()["stops"]), (0, 0))

    def test_missing_python_environment_explains_setup(self):
        self.python.unlink()
        result = self.run_launcher("-start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("./install.sh", result.stderr)
        self.assertEqual(self.get_state()["starts"], 0)

    def test_missing_frontend_explains_build(self):
        self.dist.unlink()
        result = self.run_launcher("-start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("./install.sh", result.stderr)
        self.assertEqual(self.get_state()["starts"], 0)

    def test_usage_does_not_launch_or_stop(self):
        for args in [(), ("start",), ("-start", "-stop")]:
            with self.subTest(args=args):
                self.assertEqual(self.run_launcher(*args).returncode, 2)
        help_result = self.run_launcher("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("-start | -stop", help_result.stdout)
        self.assertEqual((self.get_state()["starts"], self.get_state()["stops"]), (0, 0))

    def test_remote_owner_is_named_before_start_and_live_log_is_preserved(self):
        self.set_state(remote_owner='login-test-1.example.test')
        log = self.root / 'paper_platform/.runtime/launcher/preview.log'
        log.parent.mkdir(parents=True); log.write_text('Live server log retained')
        result = self.run_launcher('--start')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('login-test-1.example.test', result.stderr)
        self.assertEqual(log.read_text(), 'Live server log retained')
        self.assertEqual((self.get_state()['starts'], self.get_state()['stops']), (0, 0))

    def test_stop_on_wrong_host_reports_owner_without_stopping_it(self):
        self.set_state(remote_owner='login-test-1.example.test')
        result = self.run_launcher('--stop')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('login-test-1.example.test', result.stderr)
        self.assertEqual(self.get_state()['stops'], 0)

    def test_double_dash_aliases_start_and_wait_for_shutdown(self):
        self.assertEqual(self.run_launcher('--start').returncode, 0)
        stopped = self.run_launcher('--stop')
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn('wait', self.get_state()['guard_checks'])

    def test_status_checks_readiness_without_starting_or_stopping(self):
        self.set_state(active=True, ready=True)
        self.assertIn('running and responding', self.run_launcher('--status').stdout)
        self.set_state(ready=False)
        self.assertNotEqual(self.run_launcher('--status').returncode, 0)
        self.assertEqual((self.get_state()['starts'], self.get_state()['stops']), (0, 0))


if __name__ == "__main__":
    unittest.main()
