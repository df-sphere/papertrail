"""Isolated loopback Git-over-SSH fixture. Never reads or changes user SSH files."""
import getpass
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time


class GitSSHServer:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.repo = self.directory / 'paper.git'
        self.authorized_keys = self.directory / 'authorized_keys'
        self.known_hosts = self.directory / 'known_hosts'
        self.process = None

    def start(self):
        sshd = shutil.which('sshd') or '/usr/sbin/sshd'
        host_key = self.directory / 'host_key'
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(host_key)], check=True, capture_output=True)
        subprocess.run(['git', 'init', '--bare', str(self.repo)], check=True, capture_output=True)
        self.authorized_keys.write_text(''); self.authorized_keys.chmod(0o600)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.url = f'ssh://{getpass.getuser()}@127.0.0.1:{self.port}{self.repo}'
        self.known_hosts.write_text(f'[127.0.0.1]:{self.port} ' + host_key.with_suffix('.pub').read_text())
        self.known_hosts.chmod(0o600)
        # Authenticate only the test key, and allow only Git RPCs for this fixture.
        wrapper = self.directory / 'git_rpc.py'
        wrapper.write_text('import os, shlex\nfrom pathlib import Path\n'
            'args=shlex.split(os.environ.get("SSH_ORIGINAL_COMMAND", ""))\n'
            f'if len(args)!=2 or args[0] not in ("git-upload-pack", "git-receive-pack") or Path(args[1]).resolve()!=Path({str(self.repo)!r}).resolve(): raise SystemExit(126)\n'
            'os.execvp(args[0],args)\n')
        config = self.directory / 'sshd_config'
        config.write_text(f'Port {self.port}\nListenAddress 127.0.0.1\nHostKey "{host_key}"\n'
            f'AuthorizedKeysFile "{self.authorized_keys}"\nPidFile "{self.directory / "sshd.pid"}"\n'
            f'AllowUsers {getpass.getuser()}\nStrictModes no\nUsePAM no\n'
            'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPubkeyAuthentication yes\n'
            'PermitRootLogin prohibit-password\nAllowAgentForwarding no\nAllowTcpForwarding no\nX11Forwarding no\n'
            f'ForceCommand {shlex.join([sys.executable, str(wrapper)])}\nLogLevel ERROR\n')
        self.log = (self.directory / 'sshd.log').open('w')
        self.process = subprocess.Popen([sshd, '-D', '-e', '-f', str(config)], stdout=self.log, stderr=self.log, start_new_session=True)
        for _ in range(100):
            if self.process.poll() is not None:
                self.log.flush()
                raise RuntimeError('SSH fixture failed: ' + (self.directory / 'sshd.log').read_text())
            try:
                with socket.create_connection(('127.0.0.1', self.port), timeout=.2):
                    return self
            except OSError:
                time.sleep(.05)
        raise RuntimeError('SSH fixture did not start')

    def authorize(self, public_key):
        self.authorized_keys.write_text(public_key + '\n')

    def stop(self):
        if self.process:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            self.process.wait(timeout=10)
            self.log.close()


if __name__ == '__main__':
    fixture = GitSSHServer(sys.argv[1])
    try:
        fixture.start()
        print(json.dumps({'git_url': fixture.url, 'known_hosts': str(fixture.known_hosts),
                          'authorized_keys': str(fixture.authorized_keys), 'repo': str(fixture.repo)}), flush=True)
        stopped = False
        def stop(*_):
            global stopped
            stopped = True
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        while not stopped:
            time.sleep(.1)
    finally:
        fixture.stop()
