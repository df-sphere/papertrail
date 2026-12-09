"""Private installation recovery; no privileged service or package operations."""
import io
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace

from deploy import portable as manager, private_runtime as runtime
from deploy.storage import Layout, atomic_json, read_json, validate_mount, operation_lock
from deploy.release import DeploymentError, digest
from deploy.portable_services import unit
from test_deployment import BundleFixture
import setup_cli


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='papertrail private ');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'installation';self.layout=Layout(self.root).reserve()

    def test_directory_and_files_are_private_and_repeated_reservation_retains_identity(self):
        self.assertEqual(self.root.stat().st_mode & 0o777,0o700)
        before=read_json(self.layout.marker)
        self.layout.reserve()
        self.assertEqual(read_json(self.layout.marker),before)

    def test_approved_service_traversal_is_exact_and_preserves_private_contents(self):
        compiler=self.layout.tools/'latex-fixture';compiler.mkdir(mode=0o700)
        self.layout.database.mkdir(mode=0o700)
        private=[self.layout.config/'app.json',self.layout.control/'database.json',self.layout.runtime/'paper',
                 self.layout.backups/'backup',compiler/'compile.lock',compiler/'secret-fixture']
        for path in private:
            path.write_text('private');path.chmod(0o600)
        untouched=[self.layout.runtime,self.layout.database,self.layout.backups,self.layout.control,
                   self.layout.cache,self.layout.releases,self.root.parent]
        modes={p:p.stat().st_mode for p in untouched}
        self.layout.prepare_service_paths(compiler)
        for path in (self.root,self.layout.tools,self.layout.config,self.layout.logs,self.layout.temp,compiler):
            self.assertEqual(path.stat().st_mode & 0o777,0o711)
        for path,mode in modes.items():self.assertEqual(path.stat().st_mode,mode)
        for path in private:
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(path.read_text(),'private')
        self.layout.prepare_service_paths(compiler)  # Idempotent on retry.

    def test_service_traversal_rejects_symlinks_and_outside_compilers_before_chmod(self):
        outside=self.root.parent/'outside';outside.mkdir(mode=0o700)
        linked=self.layout.tools/'latex-linked';linked.symlink_to(outside,target_is_directory=True)
        for compiler in (outside,linked):
            with self.subTest(compiler=compiler),self.assertRaises(DeploymentError):
                self.layout.prepare_service_paths(compiler)
            self.assertEqual(self.root.stat().st_mode & 0o777,0o700)
            self.assertEqual(outside.stat().st_mode & 0o777,0o700)

    def test_concurrent_reservation_and_install_locks_are_rejected(self):
        with operation_lock(self.root/'.reserve.lock'):
            with self.assertRaisesRegex(DeploymentError,'Another operation'):self.layout.reserve()
        with self.layout.lock():
            with self.assertRaisesRegex(DeploymentError,'Another operation'):
                with self.layout.lock():pass

    def test_dependency_child_keeps_install_lock_after_parent_releases_it(self):
        path=self.layout.control/'child-test.lock'
        with operation_lock(path) as fd:
            child=subprocess.Popen([sys.executable,'-c','import sys;sys.stdin.read()'],stdin=subprocess.PIPE,pass_fds=(fd,))
        try:
            with self.assertRaisesRegex(DeploymentError,'Another operation'):
                with operation_lock(path):pass
        finally:child.communicate(timeout=5)
        with operation_lock(path):pass

    def test_automatic_service_start_is_blocked_during_unfinished_activation(self):
        from deploy.portable_service import serve
        atomic_json(self.layout.root/'.activation-block.json',{'reason':'interrupted migration'})
        with patch('deploy.portable_service.Layout.check'),patch('deploy.portable_service.subprocess.Popen') as process:
            with self.assertRaisesRegex(SystemExit,'activation is blocked'):
                serve(str(self.layout.root),'application')
        process.assert_not_called()

    def test_lock_symlinks_are_not_followed(self):
        secret=self.root/'preserve';secret.write_text('original')
        link=self.root/'unsafe.lock';link.symlink_to(secret)
        with self.assertRaises(OSError):
            with operation_lock(link):pass
        self.assertEqual(secret.read_text(),'original')

    def test_local_shutdown_refuses_a_reused_pid(self):
        atomic_json(self.layout.control/'local-process.json',{'host':__import__('socket').getfqdn(),'pid':os.getpid()})
        with patch.object(manager,'active',return_value=True),patch.object(manager.os,'kill') as kill:
            with self.assertRaisesRegex(DeploymentError,'identity changed'):
                manager.stop(self.layout,{'mode':'local','release':'/unrelated/release'})
        kill.assert_not_called()

    def test_interrupted_initial_reservation_is_rebuilt_only_with_saved_id(self):
        root=self.root.parent/'interrupted';root.mkdir(mode=0o700)
        token='1'*32;(root/('.reservation-'+token)).write_text('{incomplete')
        with self.assertRaises(DeploymentError):Layout(root).reserve()
        Layout(root).reserve(token)
        self.assertEqual(read_json(root/'.papertrail.json')['id'],token)

    def test_only_recorded_incomplete_artifacts_can_be_cleared(self):
        path=self.layout.tools/'partial';self.layout.artifact(path);path.mkdir();(path/'half').touch()
        self.layout.remove_partial(path);self.assertFalse(path.exists())
        for path in (self.layout.database,self.layout.tools/'unknown'):
            path.mkdir()
            with self.assertRaises(DeploymentError):self.layout.remove_partial(path)
            self.assertTrue(path.exists())
        complete=self.layout.tools/'complete';self.layout.artifact(complete);complete.mkdir();self.layout.artifact(complete,True)
        with self.assertRaises(DeploymentError):self.layout.remove_partial(complete)
        with self.assertRaises(DeploymentError):self.layout.artifact(complete)

    def test_missing_mount_changed_host_and_open_permissions_block_writes(self):
        marker=read_json(self.layout.marker)
        with patch('deploy.storage.mount_info',return_value={'target':'/','source':'other','fstype':'ext4','options':'rw'}):
            with self.assertRaisesRegex(DeploymentError,'mount changed'):self.layout.check()
        atomic_json(self.layout.marker,dict(marker,host='other-host'))
        with self.assertRaisesRegex(DeploymentError,'other-host'):self.layout.check()
        atomic_json(self.layout.marker,marker);self.root.chmod(0o777)
        with self.assertRaisesRegex(DeploymentError,'permissions'):self.layout.check()

    def test_nfs_requires_hard_and_postgres(self):
        for options in ('rw,soft','rw,hard,softreval','ro,hard','rw,hard,noexec'):
            with self.subTest(options=options),self.assertRaises(DeploymentError):validate_mount({'fstype':'nfs4','options':options},'https')
        validate_mount({'fstype':'nfs4','options':'rw,hard'},'https')
        with self.assertRaisesRegex(DeploymentError,'PostgreSQL'):validate_mount({'fstype':'nfs4','options':'rw,hard'},'local')

    def test_service_namespace_accepts_only_bind_of_recorded_filesystem(self):
        recorded=read_json(self.layout.marker)['mount']
        bound=dict(recorded,target=str(self.root),source=recorded['source']+'[/subtree]',options='ro')
        with patch('deploy.storage.mount_info',return_value=bound):
            self.layout.check(service_namespace=True)
            with self.assertRaises(DeploymentError):self.layout.check()
        bound['source']='another-export'
        with patch('deploy.storage.mount_info',return_value=bound),self.assertRaises(DeploymentError):
            self.layout.check(service_namespace=True)

    def test_public_port_detection_never_requires_binding_as_root(self):
        with patch.object(manager.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='')) as run:
            manager.public_ports()
        self.assertEqual(run.call_count,2)
        self.assertTrue(all(c.args[0][0]=='ss' for c in run.call_args_list))
        with patch.object(manager.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='LISTEN')),self.assertRaisesRegex(DeploymentError,'occupied'):
            manager.public_ports()

    def test_environment_caches_and_temporary_work_stay_inside_destination(self):
        values=self.layout.environment()
        for name in ('HOME','TMPDIR','TEMP','TMP','PIP_CACHE_DIR','npm_config_cache','MAMBA_ROOT_PREFIX','CONDA_PKGS_DIRS'):
            self.assertTrue(Path(values[name]).is_relative_to(self.root),name)

    def test_unsafe_archives_are_rejected(self):
        for name,link in [('../outside',None),('escape','/etc'),('bad\\file',None)]:
            archive=self.root/'bad.tar.gz'
            with tarfile.open(archive,'w:gz') as out:
                entry=tarfile.TarInfo(name)
                if link:entry.type=tarfile.SYMTYPE;entry.linkname=link
                else:entry.size=1
                out.addfile(entry,None if link else io.BytesIO(b'x'))
            with self.subTest(name=name),self.assertRaises(DeploymentError):runtime.unpack(archive,self.layout.temp/'unpack')
            shutil.rmtree(self.layout.temp/'unpack',ignore_errors=True)

    def test_hash_verified_download_retries_and_reuses_completed_bytes(self):
        spec={'url':'https://example.org/tool','sha256':digest(b'good')}
        (self.layout.downloads/(spec['sha256']+'.partial')).write_bytes(b'half')
        with patch.object(runtime,'urlopen',return_value=io.BytesIO(b'wrong')):
            with self.assertRaisesRegex(DeploymentError,'checksum'):runtime.download(self.layout,spec)
        with patch.object(runtime,'urlopen',return_value=io.BytesIO(b'good')) as fetch:
            runtime.download(self.layout,spec);runtime.download(self.layout,spec)
        fetch.assert_called_once()

    def test_database_initialization_retry_preserves_credential_and_real_database(self):
        settings={'postgres':'/private/bin'}
        def failed(layout,args,**kw):
            destination=Path(args[args.index('-D')+1]);destination.mkdir();(destination/'half').touch()
            raise DeploymentError('interrupted initdb')
        with patch.object(manager,'execute',side_effect=failed):
            with self.assertRaises(DeploymentError):manager.init_database(self.layout,settings)
        self.assertFalse(self.layout.database.exists())
        secret=read_json(self.layout.control/'database.json')
        def success(layout,args,**kw):
            destination=Path(args[args.index('-D')+1]);destination.mkdir();(destination/'PG_VERSION').write_text('16\n')
        with patch.object(manager,'execute',side_effect=success) as run:
            manager.init_database(self.layout,settings);manager.init_database(self.layout,settings)
        run.assert_called_once()
        self.assertEqual(read_json(self.layout.control/'database.json'),secret)
        self.assertFalse((self.layout.database/'half').exists())

    def test_unrecognized_database_never_cleared(self):
        self.layout.database.mkdir();(self.layout.database/'valuable').write_text('existing')
        with self.assertRaisesRegex(DeploymentError,'preserved'):manager.init_database(self.layout,{'postgres':'/not-executed'})
        self.assertEqual((self.layout.database/'valuable').read_text(),'existing')

    def test_unit_sandbox_uses_selected_paths_and_never_runs_as_root(self):
        settings={'release':str(self.layout.releases/'version'),'python':'/private/python','latex':str(self.layout.tools/'latex')}
        result=unit(self.layout,settings,'application')
        self.assertIn('RequiresMountsFor=',result);self.assertIn(str(self.root),result)
        self.assertIn('NoNewPrivileges=yes',result);self.assertIn('ProtectHome=tmpfs',result)
        self.assertNotIn('User=root',result);self.assertNotIn('/var/lib/papertrail',result)
        self.assertIn('ExecStart=:"/usr/bin/env" "--" "/private/python"',result)

    def test_registration_passes_static_units_by_stdin_without_root_reading_nfs(self):
        settings={'proxy':'external','latex':str(self.layout.tools/'latex')}
        with patch.object(manager.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as run:
            with patch.object(manager,'unit',return_value='[Unit]\nDescription=fixture\n'):
                manager.register(self.layout,settings)
        copies=[call for call in run.call_args_list if 'install' in call.args[0]]
        self.assertEqual(len(copies),2)
        for call in copies:
            self.assertIn('/dev/stdin',call.args[0])
            self.assertEqual(call.kwargs['input'],'[Unit]\nDescription=fixture\n')
            self.assertFalse(any(str(self.layout.root) in arg for arg in call.args[0]))

    def test_failed_systemd_storage_probe_changes_no_permissions_or_units(self):
        before=self.root.stat().st_mode
        with patch.object(manager.subprocess,'run',return_value=SimpleNamespace(returncode=1)) as run:
            with self.assertRaisesRegex(DeploymentError,'No additional permissions were changed'):
                manager.register(self.layout,{'latex':str(self.layout.tools/'latex')})
        run.assert_called_once()
        self.assertIn('stat',run.call_args.args[0])
        self.assertEqual(self.root.stat().st_mode,before)


class LifecycleTests(BundleFixture):
    def setUp(self):
        super().setUp()
        self.layout=Layout(self.root/'private').reserve()
        self.args=setup_cli.parser().parse_args(['install','--mode','local','--port','18770','--root-password-stdin'])

    def test_interrupted_venv_is_rebuilt_without_touching_data(self):
        (self.layout.runtime/'paper').write_text('preserve')
        with patch.object(runtime,'python',return_value=Path('/private/python')),patch.object(manager,'execute',side_effect=DeploymentError('pip failed')):
            with self.assertRaises(DeploymentError):manager.prepare_release(self.layout,self.bundle,self.manifest)
        destination=self.layout.releases/(self.manifest['version']+'-'+self.manifest['release_id'][:16])
        (destination/'partial-dependency').touch()
        with patch.object(runtime,'python',return_value=Path('/private/python')),patch.object(manager,'execute'):
            manager.prepare_release(self.layout,self.bundle,self.manifest)
        self.assertFalse((destination/'partial-dependency').exists())
        self.assertEqual((self.layout.runtime/'paper').read_text(),'preserve')

    def lifecycle_mocks(self):
        for name in ('prerequisites','prepare_release','prepare_latex','manage','active','stop','start'):
            context=patch.object(manager,name);value=context.start();self.addCleanup(context.stop);setattr(self,name,value)
        self.prepare_release.return_value=self.app
        self.prepare_latex.return_value=self.layout.tools/'latex'
        self.active.return_value=False
        self.manage.return_value='present'
        context=patch.object(runtime,'python',return_value=Path('/private/python'));context.start();self.addCleanup(context.stop)

    def test_interrupted_migration_can_resume_without_resetting_account_or_paper(self):
        self.lifecycle_mocks();(self.layout.runtime/'paper').write_text('keep')
        self.manage.side_effect=DeploymentError('migration interrupted')
        with self.assertRaisesRegex(DeploymentError,'migration interrupted'):
            manager.install(self.layout,self.args,'source-one',lambda:self.bundle)
        config=read_json(self.layout.config/'app.json')
        self.assertEqual(read_json(self.layout.operation)['phase'],'migrating')
        self.manage.side_effect=None
        result=manager.install(self.layout,self.args,'source-one',lambda:self.bundle)
        self.assertFalse(self.layout.operation.exists());self.assertEqual(result['layout'],2)
        self.assertEqual(read_json(self.layout.config/'app.json'),config)
        self.assertEqual((self.layout.runtime/'paper').read_text(),'keep')
        self.assertFalse(any('--password-stdin' in call.args for call in self.manage.call_args_list))

    def test_https_install_prepares_approved_paths_before_registering_services(self):
        self.lifecycle_mocks()
        self.args.mode='https';self.args.domain='papers.example.org';self.args.proxy='external'
        compiler=self.layout.tools/'latex-fixture';compiler.mkdir(mode=0o700)
        self.prepare_latex.return_value=compiler
        def register(layout,settings):
            self.assertEqual(layout.config.stat().st_mode & 0o777,0o711)
            self.assertEqual(compiler.stat().st_mode & 0o777,0o711)
            self.assertEqual((layout.config/'app.json').stat().st_mode & 0o777,0o600)
            self.assertEqual(layout.runtime.stat().st_mode & 0o777,0o700)
        with patch.object(runtime,'postgres',return_value=Path('/private/pg')),patch.object(manager,'init_database'),\
             patch.object(manager,'service'),patch.object(manager,'provision_database'),patch.object(manager,'register',side_effect=register) as units:
            result=manager.install(self.layout,self.args,'https-source',lambda:self.bundle)
        units.assert_called_once();self.assertEqual(result['mode'],'https')

    def test_interrupted_install_rejects_other_revision_or_settings(self):
        atomic_json(self.layout.operation,{'kind':'install','source_digest':'original','mode':'local','port':18770,'domain':'localhost','proxy':'external'})
        with self.assertRaisesRegex(DeploymentError,'exact source'):manager.install(self.layout,self.args,'different',Mock())
        self.args.port=18771
        with self.assertRaisesRegex(DeploymentError,'saved port'):manager.install(self.layout,self.args,'original',Mock())

    def test_pending_destination_blocks_legacy_preview_fallback(self):
        pointer=self.root/'launcher/installation.json'
        atomic_json(pointer.with_name('destination.json'),{'install_dir':str(self.layout.root)})
        with patch.object(setup_cli,'STATE',pointer),patch.object(setup_cli,'read_state',return_value=None),patch.object(setup_cli,'execute') as execute:
            with self.assertRaisesRegex(DeploymentError,'incomplete'):
                setup_cli.run_site(setup_cli.parser().parse_args(['run','--skip-email']))
        execute.assert_not_called()

    def test_upgrade_retry_keeps_original_backup_and_does_not_reinitialize_database(self):
        self.lifecycle_mocks()
        old=dict(self.manifest,release_id='previous',version='0.26.0')
        # Use a supported prior patch within this fixture's declared range.
        old.update(version='0.27.0',source_digest='old-source',mode='local',port=18770,
                   proxy='external',domain='localhost',release=str(self.app),migrations={},format=1)
        new_bundle,new_manifest=self.newer('0.27.1')
        atomic_json(self.layout.installation,old)
        self.manage.side_effect=DeploymentError('migration failed')
        with patch.object(manager,'snapshot',return_value=self.layout.backups/'original') as snapshot:
            with self.assertRaisesRegex(DeploymentError,'migration failed'):
                manager.install(self.layout,self.args,'new-source',lambda:new_bundle)
            self.manage.side_effect=None
            manager.install(self.layout,self.args,'new-source',lambda:new_bundle)
        snapshot.assert_called_once()
        self.assertEqual(read_json(self.layout.installation)['version'],'0.27.1')

    def test_unsafe_root_or_existing_directory_is_not_adopted(self):
        with self.assertRaises(DeploymentError):Layout('/')
        occupied=self.root/'occupied';occupied.mkdir();(occupied/'valuable').write_text('keep')
        with self.assertRaises(DeploymentError):Layout(occupied).reserve()
        self.assertEqual((occupied/'valuable').read_text(),'keep')

    def backup_fixture(self):
        from deploy.release import inspect_bundle
        release=self.layout.releases/'fixture';inspect_bundle(self.bundle,release)
        state={'mode':'local','proxy':'external','release':str(release),'port':18770,'domain':'localhost','version':self.manifest['version']}
        atomic_json(self.layout.installation,state);atomic_json(self.layout.config/'service.json',state)
        (self.layout.runtime/'paper').write_text('original paper')
        with patch.object(manager,'stop'):backup=manager.snapshot(self.layout,state)
        return state,backup

    def test_matching_backup_restores_data_and_retains_replaced_files(self):
        state,backup=self.backup_fixture()
        (self.layout.runtime/'paper').write_text('new paper')
        with patch.object(manager,'stop'),patch.object(manager,'manage'):
            manager.restore(self.layout,backup)
        self.assertEqual((self.layout.runtime/'paper').read_text(),'original paper')
        previous=list(self.layout.temp.glob('before-restore-*'))
        self.assertEqual((previous[0]/'data/paper').read_text(),'new paper')
        self.assertFalse(self.layout.operation.exists())

    def test_corrupt_backup_fails_before_stopping(self):
        state,backup=self.backup_fixture();(backup/'data/paper').write_text('corrupt')
        with patch.object(manager,'stop') as stop,self.assertRaisesRegex(DeploymentError,'checksum'):
            manager.restore(self.layout,backup)
        stop.assert_not_called()

    def test_interrupted_restore_during_swap_resumes_without_resetting_saved_data(self):
        state,backup=self.backup_fixture();(self.layout.runtime/'paper').write_text('new')
        original=Path.rename
        def rename(path,target):
            if path.name=='config' and path.parent.name.startswith('restore-'):raise OSError('interrupted swap')
            return original(path,target)
        with patch.object(manager,'stop'),patch.object(manager,'manage'),patch.object(Path,'rename',rename):
            with self.assertRaises(OSError):manager.restore(self.layout,backup)
        self.assertEqual(read_json(self.layout.operation)['phase'],'swapping')
        with patch.object(manager,'stop'),patch.object(manager,'manage'):manager.restore(self.layout,backup)
        self.assertEqual((self.layout.runtime/'paper').read_text(),'original paper')

    def test_port_change_failure_rolls_back_and_can_be_retried(self):
        settings={'mode':'local','proxy':'external','port':18770}
        atomic_json(self.layout.installation,settings)
        with patch.object(manager,'active',return_value=True),patch.object(manager,'stop'),patch.object(manager,'start',side_effect=[DeploymentError('failed'),None]):
            with self.assertRaisesRegex(DeploymentError,'failed'):manager.change_port(self.layout,settings,18771)
        self.assertEqual(read_json(self.layout.installation)['port'],18770)
        with patch.object(manager,'stop'),patch.object(manager,'start'):
            manager.change_port(self.layout,settings,18771)
        self.assertEqual(read_json(self.layout.installation)['port'],18771)
        self.assertFalse((self.layout.control/'port-change.json').exists())


if __name__=='__main__':unittest.main()
