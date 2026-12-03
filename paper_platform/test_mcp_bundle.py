"""Packaging tests use fake wheels and temporary folders; never real credentials."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from build_mcp_client import build, minimum_glibc, wheel_requirements

spec = importlib.util.spec_from_file_location('bundle_setup', Path(__file__).with_name('client_bundle') / 'setup.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.wheels = self.root / 'wheels'; self.wheels.mkdir()
        self.wheel = self.make_wheel('mcp', '2.3.0')
        self.version = f'{sys.version_info.major}.{sys.version_info.minor}'

    def make_wheel(self, name, version):
        path = self.wheels / f'{name}-{version}-py3-none-any.whl'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(f'{name}-{version}.dist-info/METADATA', f'Name: {name}\nVersion: {version}\n')
            archive.writestr(f'{name}-{version}.dist-info/licenses/LICENSE', 'Synthetic license retained')
        return path

    def test_bundle_is_complete_relocatable_and_copies_only_distribution_files(self):
        (self.wheels / '.env').write_text('PAPER_API_TOKEN=synthetic-do-not-copy')
        destination = self.root / 'copy with spaces'
        manifest = build(destination, self.version, wheelhouse=self.wheels)
        self.assertEqual((destination / 'mcp_server.py').read_bytes(), Path(__file__).with_name('mcp_server.py').read_bytes())
        self.assertEqual((destination / 'wheels' / self.wheel.name).read_bytes(), self.wheel.read_bytes())
        self.assertEqual(installer.verify(destination), manifest)
        self.assertEqual(set(path.name for path in destination.iterdir()), {'mcp_server.py', 'README.md', 'setup.py', 'run.sh', 'requirements.lock.txt', 'bundle.json', 'wheels'})
        self.assertIn('mcp==2.3.0 --hash=sha256:', (destination / 'requirements.lock.txt').read_text())
        self.assertNotIn(str(self.root), (destination / 'bundle.json').read_text())
        moved = self.root / 'relocated'; destination.rename(moved)
        self.assertEqual(installer.verify(moved), manifest)

    def test_refuses_existing_destination_without_modifying_it(self):
        destination = self.root / 'existing'; destination.mkdir()
        secret = destination / 'token'; secret.write_text('preserve synthetic token')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            build(destination, self.version, wheelhouse=self.wheels)
        self.assertEqual(secret.read_text(), 'preserve synthetic token')

    def test_dependency_corruption_is_reported_before_installing(self):
        destination = self.root / 'client'
        build(destination, self.version, wheelhouse=self.wheels)
        (destination / 'wheels' / self.wheel.name).write_bytes(b'corrupted')
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            installer.verify(destination)
        self.assertFalse((destination / '.venv').exists())

    def test_wrong_python_is_reported_before_installing(self):
        destination = self.root / 'client'
        manifest = build(destination, self.version, wheelhouse=self.wheels)
        manifest['python'] = '3.99'
        (destination / 'bundle.json').write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, 'requires CPython 3.99'):
            installer.verify(destination)

    def test_linux_requirement_uses_the_lowest_supported_tag_per_wheel(self):
        (self.wheels / 'a-cp313-manylinux2014_x86_64.manylinux_2_28_x86_64.whl').touch()
        (self.wheels / 'b-cp313-manylinux_2_34_x86_64.whl').touch()
        self.assertEqual(minimum_glibc(self.wheels), [2, 34])

    def test_old_linux_is_reported_before_installing(self):
        destination = self.root / 'client'
        manifest = build(destination, self.version, wheelhouse=self.wheels)
        manifest['minimum_glibc'] = [2, 34]
        (destination / 'bundle.json').write_text(json.dumps(manifest))
        with patch.object(installer.platform, 'libc_ver', return_value=('glibc', '2.31')):
            with self.assertRaisesRegex(ValueError, 'glibc 2.34'):
                installer.verify(destination)

    def test_duplicate_package_versions_and_symlink_wheels_are_rejected(self):
        other = self.make_wheel('mcp', '1.0.0')
        with self.assertRaisesRegex(ValueError, 'exactly one wheel'):
            wheel_requirements(self.wheels)
        other.unlink()
        alias = self.wheels / 'alias.whl'; alias.symlink_to(self.wheel)
        with self.assertRaisesRegex(ValueError, 'symlinks'):
            build(self.root / 'client', self.version, wheelhouse=self.wheels)
        self.assertFalse((self.root / 'client').exists())

    def test_setup_never_installs_over_an_unrelated_directory(self):
        target = self.root / 'unrelated'; target.mkdir()
        existing = target / 'keep.txt'; existing.write_text('Keep')
        output = io.StringIO()
        with patch.object(installer, 'verify', return_value={'version': 'test', 'python': self.version, 'platform': 'test'}), \
                patch.object(installer.venv, 'EnvBuilder') as creator, contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            self.assertEqual(installer.main(['--venv', str(target)]), 1)
        creator.assert_not_called()
        self.assertEqual(existing.read_text(), 'Keep')

    def test_setup_install_commands_are_offline_and_do_not_forward_token(self):
        target = self.root / 'new environment'
        output = io.StringIO()
        with patch.object(installer, 'verify', return_value={'version': 'test', 'python': self.version, 'platform': 'test'}), \
                patch.object(installer.venv, 'EnvBuilder') as creator, patch.object(installer.subprocess, 'run') as run, \
                patch.dict(installer.os.environ, {'PAPER_API_TOKEN': 'do-not-forward', 'PIP_INDEX_URL': 'https://unused.invalid'}), contextlib.redirect_stdout(output):
            self.assertEqual(installer.main(['--venv', str(target)]), 0)
        creator.return_value.create.assert_called_once_with(target)
        command = run.call_args_list[0].args[0]
        self.assertIn('--no-index', command); self.assertIn('--require-hashes', command)
        self.assertIn('--only-binary=:all:', command)
        for call in run.call_args_list:
            self.assertNotIn('PAPER_API_TOKEN', call.kwargs['env'])
            self.assertNotIn('PIP_INDEX_URL', call.kwargs['env'])


if __name__ == '__main__':
    unittest.main()
