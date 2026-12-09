"""Destination recovery before downloads; fixtures never install host services."""
import io
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import install_bootstrap as bootstrap
from deploy.release import DeploymentError
from deploy.storage import Layout, atomic_json, read_json, operation_lock


class LaunchedSetup(Exception):
    pass


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='papertrail bootstrap ')
        self.addCleanup(temporary.cleanup)
        self.folder=Path(temporary.name)
        self.app=self.folder/'source/paper_platform'
        self.launcher=self.app/'.runtime/launcher'
        self.launcher.mkdir(parents=True,mode=0o700)
        self.pending_path=self.launcher/'destination.json'
        self.old=self.folder/'never-created/placeholder'
        self.new=self.folder/'real installation'
        for target,value in [('APP',self.app)]:
            mocked=patch.object(bootstrap,target,value)
            mocked.start();self.addCleanup(mocked.stop)
        mocked=patch.object(bootstrap,'python',return_value=self.folder/'private-python')
        self.python=mocked.start();self.addCleanup(mocked.stop)
        mocked=patch.object(bootstrap.os,'execve',side_effect=LaunchedSetup)
        self.execve=mocked.start();self.addCleanup(mocked.stop)
        mocked=patch('sys.stdout',new_callable=io.StringIO)
        self.output=mocked.start();self.addCleanup(mocked.stop)

    def pending(self, **updates):
        # Match the original 0.31.0 record, without the new reserved/host fields.
        value={'install_dir':str(self.old),'reservation_id':'1'*32,
               'mount':bootstrap.mount_identity(self.old),
               'options':{'--mode':'https','--domain':'old.example.org','--port':'8770'}}
        value.update(updates)
        atomic_json(self.pending_path,value)
        return value

    def run_bootstrap(self, *args, action='install'):
        with patch.object(bootstrap.sys,'argv',['install_bootstrap.py',action,*args]):
            bootstrap.main()

    def launched(self, *args):
        with self.assertRaises(LaunchedSetup):
            self.run_bootstrap(*args)
        self.python.assert_called_once()
        return self.execve.call_args.args[1]

    def refused(self, phrase, *args, action='install'):
        before=self.pending_path.read_bytes() if self.pending_path.exists() else None
        with self.assertRaisesRegex((DeploymentError,OSError),phrase):
            self.run_bootstrap(*args,action=action)
        self.python.assert_not_called();self.execve.assert_not_called()
        after=self.pending_path.read_bytes() if self.pending_path.exists() else None
        self.assertEqual(before,after)
        self.assertFalse(self.new.exists())

    def test_failed_creation_can_retry_at_real_path_without_fresh(self):
        with patch.object(Layout,'reserve',side_effect=PermissionError('cannot create placeholder')):
            with self.assertRaisesRegex(PermissionError,'placeholder'):
                self.run_bootstrap('--install-dir',str(self.old),'--mode','https','--port','8770')
        self.assertFalse(self.old.exists())
        self.assertNotIn('reserved',read_json(self.pending_path))
        self.launched('--install-dir',str(self.new),'--mode','https','--domain','papers.example.org','--port','8770')
        saved=read_json(self.pending_path)
        self.assertEqual(saved['install_dir'],str(self.new))
        self.assertTrue(saved['reserved'])
        self.assertEqual(saved['host'],socket.getfqdn())
        self.assertIn('previous destination was unused',self.output.getvalue())
        self.assertFalse(self.old.exists())

    def test_legacy_missing_placeholder_is_replaced_and_old_options_not_inherited(self):
        self.pending()
        argv=self.launched('--install-dir='+str(self.new),'--mode','local')
        self.assertEqual(read_json(self.pending_path)['options'],{'--mode':'local'})
        self.assertNotIn('old.example.org',argv)

    def test_fresh_replaces_unused_destination_and_consumes_flag(self):
        self.pending()
        argv=self.launched('--fresh','--install-dir',str(self.new),'--mode','local')
        self.assertNotIn('--fresh',argv)
        self.assertNotIn('old.example.org',argv)
        self.assertFalse(self.old.exists())
        self.assertEqual(self.pending_path.stat().st_mode & 0o777,0o600)

    def test_fresh_resets_options_for_same_uncreated_destination(self):
        self.pending()
        self.launched('--fresh','--install-dir',str(self.old),'--mode','local')
        self.assertEqual(read_json(self.pending_path)['options'],{'--mode':'local'})

    def test_fresh_accepts_first_setup_with_no_pending_choice(self):
        self.launched('--fresh','--install-dir',str(self.new),'--mode','local')
        self.assertTrue((self.new/'.papertrail.json').is_file())

    def test_empty_unused_directory_can_be_replaced_without_removing_it(self):
        self.old.mkdir(parents=True,mode=0o700)
        self.pending()
        self.launched('--install-dir',str(self.new),'--mode','local')
        self.assertTrue(self.old.is_dir())
        self.assertEqual(list(self.old.iterdir()),[])

    def test_normal_resume_preserves_destination_reservation_and_options(self):
        previous=self.pending()
        argv=self.launched()
        saved=read_json(self.pending_path)
        self.assertEqual(saved['reservation_id'],previous['reservation_id'])
        self.assertEqual(saved['options'],previous['options'])
        self.assertTrue(saved['reserved'])
        self.assertIn('old.example.org',argv)
        self.assertEqual(read_json(self.old/'.papertrail.json')['id'],previous['reservation_id'])

    def test_started_installation_still_resumes_without_fresh(self):
        layout=Layout(self.old).reserve('1'*32)
        self.pending(reserved=True)
        data=layout.runtime/'paper';data.write_text('preserve')
        self.launched()
        self.assertEqual(data.read_text(),'preserve')

    def test_fresh_requires_explicit_destination(self):
        self.pending()
        self.refused('requires --install-dir','--fresh')

    def test_fresh_is_not_a_run_option(self):
        self.pending()
        self.refused('install.sh option','--fresh',action='run')

    def test_completed_installation_cannot_be_reset(self):
        atomic_json(self.launcher/'installation.json',{'layout':2,'install_dir':str(self.old)})
        self.refused('cannot reset an installed','--fresh','--install-dir',str(self.new))

    def test_legacy_interrupted_installation_cannot_be_reset(self):
        atomic_json(self.launcher/'installing.json',{'version':'0.30.0'})
        self.refused('legacy installation in progress','--fresh','--install-dir',str(self.new))

    def test_started_but_now_missing_destination_cannot_be_replaced(self):
        self.pending(reserved=True)
        for args in ([],['--fresh']):
            with self.subTest(args=args):
                self.refused('already created',*args,'--install-dir',str(self.new))

    def test_normal_resume_cannot_recreate_previously_reserved_missing_directory(self):
        self.pending(reserved=True)
        self.refused('ownership or permissions changed')
        self.assertFalse(self.old.exists())

    def test_unknown_files_at_old_destination_are_preserved(self):
        self.old.mkdir(parents=True)
        data=self.old/'keep';data.write_text('untouched')
        self.pending()
        for args in ([],['--fresh']):
            with self.subTest(args=args):
                self.refused('contains existing files',*args,'--install-dir',str(self.new))
                self.assertEqual(data.read_text(),'untouched')

    def test_marker_and_data_protect_older_pending_record_without_reserved_flag(self):
        layout=Layout(self.old).reserve('1'*32)
        data=layout.runtime/'paper';data.write_text('unchanged')
        self.pending()
        self.refused('contains existing files','--fresh','--install-dir',str(self.new))
        self.assertEqual(data.read_text(),'unchanged')
        self.assertEqual(read_json(layout.marker)['id'],'1'*32)

    def test_changed_or_unknown_mount_blocks_reset_even_when_path_absent(self):
        for mount in (None,{'target':'/missing','source':'lost-export','fstype':'nfs4'}):
            with self.subTest(mount=mount):
                self.pending(mount=mount)
                for args in ([],['--fresh']):
                    self.refused('mount changed or cannot be verified',*args,'--install-dir',str(self.new))

    def test_other_host_blocks_reset(self):
        self.pending(host='another-host.example.org')
        self.refused('another host','--fresh','--install-dir',str(self.new))

    def test_dangling_symlink_is_not_a_missing_destination(self):
        self.pending()
        self.old.parent.mkdir()
        self.old.symlink_to(self.folder/'missing')
        self.refused('symbolic link','--fresh','--install-dir',str(self.new))
        self.assertTrue(self.old.is_symlink())

    def test_retargeted_parent_symlink_blocks_reset(self):
        self.pending()
        target=self.folder/'changed';target.mkdir()
        self.old.parent.symlink_to(target,target_is_directory=True)
        self.refused('saved destination path changed','--fresh','--install-dir',str(self.new))

    def test_permissions_error_is_not_a_missing_destination(self):
        self.pending()
        original=Path.lstat
        def denied(path):
            if path==self.old:
                raise PermissionError('access denied')
            return original(path)
        with patch.object(Path,'lstat',denied):
            self.refused('access denied','--fresh','--install-dir',str(self.new))

    def test_fresh_and_automatic_replacement_cannot_adopt_populated_new_directory(self):
        self.pending()
        layout=Layout(self.new).reserve()
        paper=layout.runtime/'paper';paper.write_text('preserve')
        before=self.pending_path.read_bytes()
        for args in ([],['--fresh']):
            with self.subTest(args=args),self.assertRaisesRegex(DeploymentError,'contains existing files'):
                self.run_bootstrap(*args,'--install-dir',str(self.new))
            self.assertEqual(self.pending_path.read_bytes(),before)
            self.assertEqual(paper.read_text(),'preserve')
        self.python.assert_not_called()

    def test_fresh_checks_are_serialized_by_bootstrap_lock(self):
        self.pending()
        with operation_lock(self.launcher/'bootstrap.lock'):
            self.refused('Another operation','--fresh','--install-dir',str(self.new))


if __name__=='__main__':
    unittest.main()
