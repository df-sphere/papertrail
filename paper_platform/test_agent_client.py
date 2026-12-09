"""Portable client identity, recovery, integrity and compatibility contracts."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from agent_worker import Journal, Worker, APIError
from client_launch import parser
from client_protocol import server_identity, state_directory, bind_journal
from client_setup import verify_bundle
from client_assets import provider_binary, download, platform_key


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.paper, self.chat = str(uuid4()), str(uuid4())
        self.journal = Journal(self.root/'state')
        self.addCleanup(self.journal.lock_file.close)
        self.args = SimpleNamespace(agent='codex', executable='', mcp_python='python', cwd=str(self.root),
            paper_id=self.paper, branch='master', session_id='', title='', new_session=False, chat_id=None)
        self.api = Mock(url='https://papers.example.org', token='not-a-real-token')
        self.worker = Worker(self.api, self.journal, self.args)
        self.row = {'id':self.chat, 'paper_id':self.paper, 'service_id':self.worker.service_id,
                    'session_id':'native-original', 'branch':'master'}

    def open(self):
        with patch('builtins.print'):
            self.worker.create_startup_chat()

    def test_restart_reads_same_chat_without_post_and_keeps_native_identity(self):
        self.api.call.return_value = self.row
        self.open()
        self.journal.lock_file.close()
        self.journal = Journal(self.root/'state')
        self.addCleanup(self.journal.lock_file.close)
        self.worker = Worker(self.api, self.journal, self.args)
        self.api.call.reset_mock()
        self.args.paper_id = None
        self.open()
        self.api.call.assert_called_once_with(f'papers/{self.paper}/chat/{self.chat}/')
        self.assertEqual(self.journal.state['sessions'][self.chat], 'native-original')

    def test_explicit_new_session_keeps_old_chat_and_resumes_new_next_time(self):
        self.api.call.return_value = self.row
        self.open()
        self.args.new_session = True
        new = self.row | {'id':str(uuid4()), 'session_id':'native-new'}
        self.api.call.return_value = new
        self.open()
        self.assertEqual(self.api.call.call_args.args[1]['session_id'], '')
        self.assertEqual(self.journal.state['sessions'][self.chat], 'native-original')
        self.args.new_session = False
        self.open()
        self.api.call.assert_called_with(f'papers/{self.paper}/chat/{new["id"]}/')

    def test_lost_new_session_response_retries_same_key_and_body_without_flag(self):
        self.args.new_session = True
        self.api.call.side_effect = TimeoutError('lost response')
        with self.assertRaises(TimeoutError): self.open()
        original = self.api.call.call_args
        self.args.new_session = False
        self.args.paper_id = None
        self.args.title = 'Changed title must not change an uncertain request'
        self.api.call.side_effect = None; self.api.call.return_value = self.row
        self.open()
        self.assertEqual(original, self.api.call.call_args)
        self.assertNotIn('pending_startup', self.journal.state)

    def test_pending_creation_cannot_be_replaced_by_another_paper(self):
        self.api.call.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError): self.open()
        pending = dict(self.journal.state['pending_startup'])
        self.args.paper_id = str(uuid4())
        with self.assertRaisesRegex(ValueError, 'awaiting confirmation'): self.open()
        self.assertEqual(pending, self.journal.state['pending_startup'])

    def test_switching_papers_keeps_selections_and_recovers_new_paper_after_lost_reply(self):
        self.api.call.return_value=self.row
        self.open()
        second_paper=str(uuid4())
        self.args.paper_id=second_paper
        self.api.call.side_effect=TimeoutError('lost reply from second paper')
        with self.assertRaises(TimeoutError): self.open()
        original=self.api.call.call_args
        self.args.paper_id=None
        self.api.call.side_effect=None
        second=self.row | {'id':str(uuid4()), 'paper_id':second_paper, 'session_id':'second-paper-native'}
        self.api.call.return_value=second
        self.open()
        self.assertEqual(self.api.call.call_args,original)
        self.assertEqual(self.journal.state['last_startup_paper'],second_paper)
        self.assertEqual(self.journal.state['startup_chats'][self.paper],self.chat)
        self.assertEqual(self.journal.state['startup_chats'][second_paper],second['id'])

    def test_missing_or_forbidden_saved_chat_never_creates_another(self):
        self.journal.state['startup_chats'] = {self.paper:self.chat}
        for status in (403,404,500):
            self.api.call.reset_mock(); self.api.call.side_effect = APIError('hidden', status)
            with self.assertRaises(APIError): self.open()
            self.assertEqual(len(self.api.call.call_args.args), 1)

    def test_explicit_session_selects_matching_existing_chat(self):
        self.args.session_id = 'native-original'
        self.api.call.return_value = {'items':[self.row]}
        self.open()
        self.api.call.assert_called_once_with(f'papers/{self.paper}/chat/?archived=1')
        self.assertEqual(self.journal.state['startup_chats'][self.paper],self.chat)

    def test_legacy_journal_selects_only_unambiguous_chat(self):
        self.journal.state['sessions'][self.chat] = 'native-original'
        second = self.row | {'id':str(uuid4()),'session_id':'another'}
        self.journal.state['sessions'][second['id']] = 'another'
        self.api.call.return_value = {'items':[self.row, second]}
        with self.assertRaisesRegex(ValueError, 'Several existing chats'): self.open()
        self.args.chat_id = second['id']; self.api.call.return_value = second
        self.open()
        self.assertEqual(self.journal.state['startup_chats'][self.paper],second['id'])

    def test_direct_chat_rejects_different_service_and_changed_native_id(self):
        self.args.chat_id = self.chat
        self.api.call.return_value = self.row | {'service_id':str(uuid4())}
        with self.assertRaisesRegex(ValueError, 'different service'): self.open()
        self.api.call.return_value = self.row
        self.journal.state['sessions'][self.chat] = 'unrelated-native'
        with self.assertRaisesRegex(ValueError, 'differs'): self.open()

    def test_binding_survives_token_rotation_but_rejects_other_origins_agents_and_cwd(self):
        identity = {'origin':'https://papers.example.org','agent_id':'agent:123'}
        bind_journal(self.journal, identity, 'codex', self.root)
        bind_journal(self.journal, identity, 'codex', self.root)
        for changed in (identity | {'origin':'https://other.example.org'}, identity | {'agent_id':'agent:456'}):
            with self.assertRaisesRegex(ValueError, 'another website'): bind_journal(self.journal, changed, 'codex', self.root)
        with self.assertRaises(ValueError): bind_journal(self.journal, identity, 'claude', self.root)
        with self.assertRaises(ValueError): bind_journal(self.journal, identity, 'codex', self.root/'other')
        self.assertNotIn(self.api.token, self.journal.path.read_text())

    def test_profile_is_stable_and_partitioned_without_token_material(self):
        identity = {'origin':self.api.url,'agent_id':'agent:123'}
        first = state_directory(identity, 'codex','default',self.root)
        self.assertEqual(first,state_directory(dict(reversed(list(identity.items()))),'codex','default',self.root))
        self.assertNotEqual(first,state_directory(identity | {'agent_id':'agent:456'},'codex','default',self.root))
        for invalid in ('../escape','', 'a/b'):
            with self.assertRaises(ValueError): state_directory(identity,'codex',invalid,self.root)

    def test_unbound_legacy_sessions_require_matching_remote_service(self):
        identity = {'origin':self.api.url,'agent_id':'agent:123'}
        self.journal.state['sessions'][self.chat] = 'native-original'
        self.api.call.return_value = {'items':[]}
        with self.assertRaisesRegex(ValueError,'Cannot verify'):
            bind_journal(self.journal,identity,'codex',self.root,self.api)
        self.assertNotIn('binding',self.journal.state)
        self.api.call.return_value = {'items':[{'id':self.worker.service_id,
            'provider':'codex','working_directory':str(self.root)}]}
        bind_journal(self.journal,identity,'codex',self.root,self.api)
        self.assertEqual(self.journal.state['binding']['agent_id'],'agent:123')

    def test_old_server_contract_and_new_protocol_are_supported(self):
        actor = {'kind':'agent','id':'agent:123'}
        self.api.call.side_effect = [{'actor':actor}, {'version':'0.28.0'}]
        identity = server_identity(self.api)
        self.assertEqual(identity['agent_id'],'agent:123')
        self.api.call.side_effect = None
        self.api.call.return_value = {'actor':actor,'agent_worker':{'protocols':[1]}}
        self.assertEqual(server_identity(self.api),identity)

    def test_incompatible_or_unidentified_server_and_human_are_rejected(self):
        actor = {'kind':'agent','id':'agent:123'}
        for version in ('0.27.1','0.29.0','1.0.0','garbage'):
            self.api.call.side_effect = [{'actor':actor},{'version':version}]
            with self.assertRaisesRegex(ValueError,'requires Papertrail'): server_identity(self.api)
        self.api.call.side_effect = None
        for contract in ({'protocols':[2]}, None):
            self.api.call.return_value = {'actor':actor,'agent_worker':contract} if contract else {'actor':{'kind':'human'}}
            with self.assertRaises(ValueError): server_identity(self.api)

    def test_help_matches_checked_in_and_selection_flags_are_exclusive(self):
        # argparse wraps to the active terminal width; compare the help content.
        self.assertEqual(parser().format_help().split(),Path(__file__).with_name('client-help.txt').read_text().split())
        with patch('sys.stderr'), self.assertRaises(SystemExit):
            parser().parse_args(['--agent','codex','--new-session','--session-id','id'])

    def test_pre_python_lock_matches_asset_manifest_exactly(self):
        root=Path(__file__).resolve().parent
        lock=json.loads((root/'client-runtime-lock.json').read_text())
        rows={key:{'sha256':sha,'url':url} for key,sha,url in
              (line.split('\t') for line in (root/'client-python-lock.tsv').read_text().splitlines())}
        self.assertEqual(rows,{key:value['python'] for key,value in lock['platforms'].items()})

    def test_bundle_detects_tampering_extra_files_symlinks_and_other_platform(self):
        root = self.root/'bundle';root.mkdir();(root/'file.py').write_text('source')
        manifest = {'format':1,'platform':platform_key(),'files':{'file.py':hashlib.sha256(b'source').hexdigest()}}
        path = root/'client-bundle.json';path.write_text(json.dumps(manifest))
        verify_bundle(root)
        (root/'file.py').write_text('altered')
        with self.assertRaisesRegex(ValueError,'checksum'): verify_bundle(root)
        (root/'file.py').write_text('source');(root/'extra.py').write_text('unexpected')
        with self.assertRaisesRegex(ValueError,'Unexpected files'): verify_bundle(root)
        (root/'extra.py').unlink();(root/'file.py').unlink();(root/'file.py').symlink_to(self.journal.path)
        with self.assertRaisesRegex(ValueError,'Invalid bundle file'): verify_bundle(root)
        manifest['platform']='unsupported';path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,'architecture'): verify_bundle(root)

    def test_provider_override_requires_tested_version_and_never_downloads_on_mismatch(self):
        app=Path(__file__).resolve().parent
        with patch('client_assets.subprocess.run', return_value=SimpleNamespace(returncode=0,stdout='codex-cli 0.174.01')), patch('client_assets.download') as fetch:
            with self.assertRaisesRegex(ValueError,'tested codex'): provider_binary(app,'codex','/fake/codex')
            fetch.assert_not_called()
        with patch('client_assets.subprocess.run', return_value=SimpleNamespace(returncode=0,stdout='codex-cli 0.174.0')):
            self.assertEqual(provider_binary(app,'codex','/fake/codex'),'/fake/codex')

    def test_bad_download_is_not_published(self):
        output=self.root/'asset'
        response=Mock();response.url='https://public.example.org/file'
        response.read.side_effect=[b'wrong bytes',b'']
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        with patch('client_assets.urlopen',return_value=response):
            with self.assertRaisesRegex(ValueError,'checksum'): download({'url':response.url,'sha256':'0'*64},output)
        self.assertFalse(output.exists());self.assertFalse(output.with_name('asset.partial').exists())


if __name__ == '__main__':
    unittest.main()
