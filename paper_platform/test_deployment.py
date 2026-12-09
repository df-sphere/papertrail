import copy
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from deploy import manage as deploy
from deploy.release import (DeploymentError, build_bundle, compatible, digest,
                            inspect_bundle, release_id, validate_manifest, version)


class BundleFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = self.root / 'app'; self.app.mkdir()
        metadata = json.loads((Path(__file__).parent / 'release.json').read_text())
        metadata['version'] = '0.27.0'  # Fixed source release for patch/minor upgrade fixtures.
        metadata['upgrade_from'] = {'min': '0.27.0', 'max_exclusive': '0.29.0'}
        (self.app / 'release.json').write_text(json.dumps(metadata))
        for name in ('manage.py', 'serve.py', 'runtime_lock.py', 'mcp_server.py', 'requirements.lock.txt',
                     'requirements.txt', 'latex-setup.sh', 'latex-bootstrap.tex', 'latex-bootstrap-revtex.tex',
                     'DEPLOYMENT.md', 'SECURITY.md', 'config/settings.py', 'workspace/migrations/0001_initial.py',
                     'deploy/manage.py', 'deploy/release.py', 'deploy/runtime-lock.json', 'deploy/python-lock.txt'):
            path = self.app / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text('fixture\n')
        self.frontend = self.root / 'frontend'; self.frontend.mkdir()
        (self.frontend / 'index.html').write_text('<html>fixture</html>')
        self.bundle = self.root / 'release.tar.gz'
        self.manifest = build_bundle(self.app, self.frontend, self.bundle)

    def newer(self, version='0.27.1'):
        metadata = json.loads((self.app / 'release.json').read_text()); metadata['version'] = version
        (self.app / 'release.json').write_text(json.dumps(metadata))
        path = self.root / ('release-' + version + '.tar.gz')
        return path, build_bundle(self.app, self.frontend, path)


class ReleaseTests(BundleFixture):
    def test_release_extraction_is_readable_with_private_operator_umask(self):
        previous = os.umask(0o077)
        try:
            destination = self.root / 'private-umask'
            inspect_bundle(self.bundle, destination)
        finally:
            os.umask(previous)
        self.assertEqual(destination.stat().st_mode & 0o777, 0o755)
        self.assertEqual((destination / 'workspace/migrations').stat().st_mode & 0o777, 0o755)

    def test_malformed_runtime_version_ranges_are_rejected(self):
        for field, value in [('python', {'min': '3.14', 'max_exclusive': '3.11'}),
                             ('postgresql', {'min': '15', 'max_exclusive': 20})]:
            manifest = copy.deepcopy(self.manifest); manifest[field] = value
            manifest['release_id'] = release_id(manifest)
            with self.assertRaises(DeploymentError): validate_manifest(manifest)

    def test_roundtrip_preserves_source_and_excludes_runtime_secrets(self):
        hidden = self.app / '.runtime'; hidden.mkdir(); (hidden / 'private-token').write_text('not-in-package')
        output = self.root / 'second.tar.gz'
        second = build_bundle(self.app, self.frontend, output)
        self.assertEqual(self.manifest['release_id'], second['release_id'])
        self.assertEqual(inspect_bundle(output, self.root / 'extracted'), second)
        self.assertFalse((self.root / 'extracted/.runtime').exists())
        with self.assertRaises(DeploymentError): inspect_bundle(output, self.root / 'extracted')

    def test_semantic_versions_and_compatible_patch_upgrade(self):
        self.assertGreater(version('0.27.10'), version('0.27.2'))
        installed = deploy.state_for(self.manifest, 'papers.example.org')
        self.assertEqual(compatible(self.manifest, installed), 'unchanged')
        _, future = self.newer()
        self.assertEqual(compatible(future, installed), 'upgrade')
        with self.assertRaisesRegex(DeploymentError, 'Downgrades'):
            compatible(self.manifest, deploy.state_for(future, 'papers.example.org'))
        with self.assertRaises(DeploymentError): version('0.27.1-beta')

    def test_same_version_different_content_and_unknown_jump_are_refused(self):
        installed = deploy.state_for(self.manifest, 'papers.example.org')
        altered = copy.deepcopy(self.manifest); altered['files']['manage.py'] = 'a' * 64
        altered['release_id'] = release_id(altered)
        with self.assertRaisesRegex(DeploymentError, 'different contents'): compatible(altered, installed)
        installed['version'] = '0.25.0'
        _, future = self.newer()
        with self.assertRaisesRegex(DeploymentError, 'intermediate'): compatible(future, installed)

    def test_applied_migration_changes_or_deletion_block_upgrade(self):
        installed = deploy.state_for(self.manifest, 'papers.example.org')
        _, future = self.newer()
        future['files']['workspace/migrations/0001_initial.py'] = 'b' * 64
        future['release_id'] = release_id(future)
        with self.assertRaisesRegex(DeploymentError, 'migration'): compatible(future, installed)

    def test_minor_upgrade_may_explicitly_support_previous_minor(self):
        installed = deploy.state_for(self.manifest, 'papers.example.org')
        _, future = self.newer('0.28.0')
        # The upper bound describes source versions, not the target version.
        future['upgrade_from'] = {'min': '0.27.0', 'max_exclusive': '0.28.0'}
        future['release_id'] = release_id(future)
        self.assertEqual(compatible(future, installed), 'upgrade')

    def test_archive_corruption_and_links_are_rejected_before_extraction(self):
        for kind in ('tamper', 'link', 'extra'):
            output = self.root / (kind + '.tar.gz')
            with tarfile.open(self.bundle, 'r:gz') as source, tarfile.open(output, 'w:gz') as target:
                for item in source.getmembers():
                    data = source.extractfile(item).read()
                    if item.name == 'manage.py' and kind == 'tamper': data = b'changed'; item.size = len(data)
                    if item.name == 'manage.py' and kind == 'link': item.type = tarfile.SYMTYPE; item.linkname = '/etc/passwd'
                    target.addfile(item, io.BytesIO(data) if item.isfile() else None)
                if kind == 'extra': target.addfile(tarfile.TarInfo('../escaped'))
            destination = self.root / ('extracted-' + kind)
            with self.subTest(kind=kind), self.assertRaises(DeploymentError): inspect_bundle(output, destination)
            self.assertFalse(destination.exists())

    def test_unsafe_manifest_paths_and_hostname_injection_are_rejected(self):
        for name in ('../escape', '/absolute', 'a/../../escape', 'a\\b', 'a//b'):
            manifest = copy.deepcopy(self.manifest); manifest['files'][name] = 'a' * 64
            manifest['release_id'] = release_id(manifest)
            with self.subTest(name=name), self.assertRaises(DeploymentError): validate_manifest(manifest)
        for host in ('site;command', 'https://example.org', '*.example.org', 'example.org\nadmin off'):
            with self.assertRaises(DeploymentError): deploy.domain_name(host)


class LifecycleTests(BundleFixture):
    def setUp(self):
        super().setUp()
        for name in ('PREFIX', 'CONFIG', 'DATA', 'CACHE', 'PROXY_DATA', 'BACKUPS', 'UNITS'):
            value = self.root / name.lower(); value.mkdir()
            substitute = patch.object(deploy, name, value); substitute.start(); self.addCleanup(substitute.stop)
        self.owner = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        self.installed = deploy.state_for(self.manifest, 'papers.example.org')
        deploy.atomic_json(deploy.PREFIX / 'installation.json', self.installed)
        deploy.atomic_json(deploy.CONFIG / 'config.json', {'PAPER_HOSTS': 'papers.example.org', 'PAPER_SECRET_KEY': 'original-private-secret',
            'PGDATABASE': 'papertrail', 'PGUSER': 'papertrail', 'PGHOST': '/var/run/postgresql', 'PAPER_RUNTIME': str(deploy.DATA)})
        (deploy.CONFIG / 'known_hosts').write_text('verified host fixture')
        self.release = deploy.PREFIX / 'releases' / (self.manifest['version'] + '-' + self.manifest['release_id'][:12])
        inspect_bundle(self.bundle, self.release)
        (deploy.PREFIX / 'current').symlink_to(self.release)
        (self.release / 'source.tar.gz').write_bytes(self.bundle.read_bytes())

    def test_ambient_database_settings_cannot_redirect_admin_commands(self):
        with patch.dict(os.environ, {'PGHOST': 'other-server', 'PGPORT': '9999', 'PGSERVICE': 'foreign'}), \
             patch.object(deploy.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as command:
            deploy.postgres('psql', '-d', 'postgres', '-c', 'SELECT 1')
            self.assertFalse(any(key.startswith('PG') for key in command.call_args.kwargs['env']))
            self.assertIn('--host=/var/run/postgresql', command.call_args.args[0])
            self.assertIn('--port=5432', command.call_args.args[0])

    def test_manually_redirected_database_is_rejected_before_backup_or_upgrade(self):
        config = deploy.read_json(deploy.CONFIG / 'config.json')
        config['PGHOST'] = '/some-other-cluster'
        deploy.atomic_json(deploy.CONFIG / 'config.json', config)
        with self.assertRaisesRegex(DeploymentError, 'original runtime'):
            deploy.verify_installed(self.installed)

    def test_modified_installed_source_blocks_upgrade_before_service_stop(self):
        bundle, _ = self.newer()
        (self.release / 'manage.py').write_text('unmanaged edit')
        with patch.object(deploy, 'preflight') as check, patch.object(deploy, 'service') as service:
            with self.assertRaisesRegex(DeploymentError, 'modified'):
                deploy.install_or_upgrade(SimpleNamespace(command='upgrade', bundle=str(bundle), domain=None))
            check.assert_not_called(); service.assert_not_called()

    def test_abort_only_allows_preparation_before_backup_or_migration(self):
        journal = {'kind': 'upgrade', 'phase': 'preparing', 'backup': None}
        with patch.object(deploy.os, 'geteuid', return_value=0):
            for phase in ('backed_up', 'migrating', 'activating'):
                deploy.atomic_json(deploy.PREFIX / 'operation.json', {**journal, 'phase': phase})
                with self.assertRaisesRegex(DeploymentError, 'Only preparation'): deploy.main(['abort-upgrade'])
                self.assertTrue((deploy.PREFIX / 'operation.json').exists())
            deploy.atomic_json(deploy.PREFIX / 'operation.json', journal)
            deploy.main(['abort-upgrade'])
            self.assertFalse((deploy.PREFIX / 'operation.json').exists())

    def test_failed_migration_stays_stopped_and_resume_reuses_original_backup(self):
        self.installed.update(port=8870, proxy='external')
        deploy.atomic_json(deploy.PREFIX / 'installation.json', self.installed)
        bundle, manifest = self.newer()
        candidate = deploy.PREFIX / 'candidate'; candidate.mkdir()
        args = SimpleNamespace(command='upgrade', bundle=str(bundle), domain=None)
        backup = deploy.BACKUPS / 'before'; backup.mkdir()
        failure = True
        def manage(*args, **kwargs):
            if args[1] == 'migrate' and failure: raise DeploymentError('injected migration failure')
            return SimpleNamespace(stdout='present', returncode=0)
        with patch.object(deploy, 'preflight'), patch.object(deploy, 'create_user', return_value=self.owner), \
             patch.object(deploy, 'prepare_release', return_value=candidate), patch.object(deploy, 'prepare_latex', return_value=deploy.CACHE), \
             patch.object(deploy, 'stopped') as stop, patch.object(deploy, 'snapshot', return_value=backup) as snapshot, \
             patch.object(deploy, 'manage', side_effect=manage), patch.object(deploy, 'service') as service, \
             patch.object(deploy, 'write_units'), patch.object(deploy, 'wait_ready'), patch.object(deploy, 'run'), patch.object(deploy, 'security_checks'):
            with self.assertRaisesRegex(DeploymentError, 'migration failure'): deploy.install_or_upgrade(args)
            self.assertEqual(deploy.read_json(deploy.PREFIX / 'installation.json'), self.installed)
            self.assertEqual(deploy.read_json(deploy.PREFIX / 'operation.json')['phase'], 'migrating')
            self.assertFalse(any(call.args[0] == 'start' for call in service.call_args_list))
            failure = False
            deploy.install_or_upgrade(args)
            snapshot.assert_called_once()
            self.assertEqual(deploy.read_json(deploy.PREFIX / 'installation.json')['version'], '0.27.1')
            self.assertEqual(deploy.read_json(deploy.PREFIX / 'installation.json')['port'], 8870)
            self.assertEqual(deploy.read_json(deploy.PREFIX / 'installation.json')['proxy'], 'external')
            self.assertFalse((deploy.PREFIX / 'operation.json').exists())
            self.assertEqual(deploy.read_json(deploy.CONFIG / 'config.json')['PAPER_SECRET_KEY'], 'original-private-secret')

    def test_repeat_install_has_no_mutating_calls_and_unsupported_version_does_not_stop(self):
        args = SimpleNamespace(command='install', bundle=str(self.bundle), domain=None)
        with patch.object(deploy, 'preflight') as preflight, patch.object(deploy, 'service') as service:
            deploy.install_or_upgrade(args)
            preflight.assert_not_called(); service.assert_not_called()
        installed = {**self.installed, 'version': '0.28.0'}
        deploy.atomic_json(deploy.PREFIX / 'installation.json', installed)
        with patch.object(deploy, 'service') as service, self.assertRaisesRegex(DeploymentError, 'Downgrades'):
            deploy.install_or_upgrade(args)
        service.assert_not_called()

    def test_completed_backup_has_private_files_and_rejects_tampering(self):
        (deploy.DATA / 'paper.txt').write_text('original research')
        def dump(*args, **kwargs): kwargs['stdout'].write(b'fake database dump')
        with patch.object(deploy, 'as_user', side_effect=dump): backup = deploy.snapshot(self.installed)
        record, installed, _ = deploy.inspect_backup(backup)
        self.assertEqual(installed, self.installed)
        self.assertFalse(backup.stat().st_mode & 0o077)
        self.assertTrue(all(not path.stat().st_mode & 0o077 for path in backup.iterdir()))
        deploy.unpack_runtime(backup / 'runtime.tar.gz', self.root / 'restored')
        self.assertEqual((self.root / 'restored/paper.txt').read_text(), 'original research')
        (backup / 'database.dump').write_bytes(b'corrupted')
        with self.assertRaisesRegex(DeploymentError, 'checksum'): deploy.inspect_backup(backup)

    def test_restore_requires_confirmation_before_database_or_runtime_changes(self):
        with patch.object(deploy, 'as_user', side_effect=lambda *a, **k: k['stdout'].write(b'dump')):
            backup = deploy.snapshot(self.installed)
        args = SimpleNamespace(backup=str(backup), confirm_restore=None)
        with patch.object(deploy, 'postgres') as database, patch.object(deploy, 'stopped') as stop:
            with self.assertRaisesRegex(DeploymentError, 'confirm-restore'): deploy.restore(args)
            database.assert_not_called(); stop.assert_not_called()

    def test_restore_legacy_manager_refuses_new_network_before_changes(self):
        with patch.object(deploy, 'as_user', side_effect=lambda *a, **k: k['stdout'].write(b'dump')):
            backup = deploy.snapshot(self.installed)
        record, _, _ = deploy.inspect_backup(backup)
        deploy.atomic_json(deploy.PREFIX / 'installation.json', {**self.installed, 'port': 8770})
        args = SimpleNamespace(backup=str(backup), confirm_restore=record['id'])
        with patch.object(deploy, 'stopped') as stop, patch.object(deploy, 'preflight') as preflight:
            with self.assertRaisesRegex(DeploymentError, 'predates configurable ports'): deploy.restore(args)
            stop.assert_not_called(); preflight.assert_not_called()

    def test_runtime_archive_rejects_path_escape_and_symlinks(self):
        for name, kind in [('../escape', tarfile.REGTYPE), ('link', tarfile.SYMTYPE)]:
            path = self.root / ('unsafe-' + str(kind) + '.tar.gz')
            with tarfile.open(path, 'w:gz') as archive:
                member = tarfile.TarInfo(name); member.type = kind; member.linkname = '/tmp'
                archive.addfile(member)
            with self.assertRaises(DeploymentError): deploy.unpack_runtime(path, self.root / 'bad-restore')
            self.assertFalse((self.root / 'bad-restore').exists())


if __name__ == '__main__': unittest.main()
