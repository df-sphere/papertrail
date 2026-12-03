import copy
import base64
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .archive import Archive, ArchiveError, fingerprint, canonical
from .editing import render_pdf
from .latex import compile_latex, manuscript_tex, ROOT
from .models import Membership
from .auth import issue_agent
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EditingTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        User=get_user_model()
        self.alice=User.objects.create_user(username='alice',password='test-password-823',first_name='Alice')
        self.root=User.objects.create_user(username='root',password='test-password-823',is_superuser=True)
        self.bob=User.objects.create_user(username='bob',password='test-password-823')
        self.client=APIClient();self.client.force_login(self.alice)
        self.root_client=APIClient();self.root_client.force_login(self.root)
        self.reviewer=APIClient();self.reviewer.force_login(self.bob)
        self.pid=str(uuid4());self.url=f'/api/papers/{self.pid}/'
        self.initial=self.seed_paper(self.alice, self.pid, 'Original paper')
        Membership.objects.create(paper_id=self.pid,user=self.root,role='owner')
        Membership.objects.create(paper_id=self.pid,user=self.bob,role='reviewer')
        self.agents=[]
        for owner in (self.alice,self.root):
            agent,token=issue_agent(owner,'EditorAgent',[self.pid])
            # These cases test authorized direct publication; default agents
            # now require human review, which staging tests cover separately.
            agent.permissions={'publish':'allowed'}
            agent.save(update_fields=['permissions'])
            client=APIClient();client.credentials(HTTP_AUTHORIZATION='Bearer '+token);self.agents.append(client)
        self.source={'format':'markdown','title':'Edited paper','body':'## Abstract\n\nA **revised** manuscript with *emphasis*.\n\n- Retained evidence\n- Further review'}
        self.archive=Archive(self.pid)

    def envelope(self,**changes):
        return {'branch':'master','expected_head':self.initial['id'],'new_branch':'draft/alice','document':self.source,'description':'A revised description','note':'Clarified the abstract and added review items',**changes}

    def edit(self,client=None,key=None,**changes):
        return (client or self.client).post(self.url+'edit/',self.envelope(**changes),format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def test_only_root_and_its_agents_can_write_master_through_public_routes(self):
        count=len(self.archive.records())
        for client in (self.client,self.agents[0]):
            for command in ({'type':'metadata','title':'Blocked'},):
                r=client.post(self.url+'changes/',{'expected_head':self.initial['id'],'note':'Forbidden master change','command':command},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
                self.assertEqual(r.status_code,403,r.content)
            self.assertEqual(self.edit(client,new_branch=None).status_code,403)
            r=client.post(self.url+'manuscript/',{'file':SimpleUploadedFile('paper.pdf',b'%PDF-1.4\n%%EOF'),'expected_head':self.initial['id'],'note':'Blocked upload'},format='multipart',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(r.status_code,403)
        self.assertEqual(len(self.archive.records()),count)
        self.assertFalse((self.archive.path/'artifacts').exists())
        accepted=self.edit(self.root_client,new_branch=None)
        self.assertEqual(accepted.status_code,200,accepted.content)
        self.assertEqual(self.archive.head()['id'],accepted.json()['id'])
        agent_edit = self.edit(self.agents[1],new_branch=None,expected_head=accepted.json()['id'],document={**self.source,'body':'Root agent revision'})
        self.assertEqual(agent_edit.status_code,200,agent_edit.content)
        self.assertEqual(agent_edit.json()['actor']['kind'],'agent')

    def test_new_branch_edit_is_one_atomic_commit_with_source_pdf_note_and_git_file(self):
        old={p:p.read_bytes() for p in (self.archive.path/'commits').glob('*.json')}
        response=self.edit();self.assertEqual(response.status_code,200,response.content)
        record=response.json();self.assertEqual(len(self.archive.records()),2)
        self.assertEqual(record['branch_event'],'create');self.assertEqual(record['parent'],self.initial['id'])
        self.assertEqual(record['note'],self.envelope()['note']);self.assertEqual(record['actor']['label'],'Alice')
        self.assertEqual(self.archive.head()['id'],self.initial['id'])
        artifact=record['state']['manuscript'];self.assertEqual(artifact['source'],self.source)
        self.assertEqual(artifact['source_sha256'],fingerprint(canonical(self.source)))
        self.assertTrue(self.archive.artifact(artifact['sha256']).startswith(b'%PDF-'))
        content=subprocess.check_output(['git','--git-dir',str(self.archive.private/f'{self.pid}.git'),'show',record['git_commit']+':manuscript.md']).decode()
        self.assertIn(self.source['body'],content)
        for path,data in old.items():self.assertEqual(path.read_bytes(),data)

    def test_preview_publishes_nothing_and_matches_committed_pdf(self):
        preview=self.client.post(self.url+'edit/preview/',self.envelope(),format='json')
        self.assertEqual(preview.status_code,200,preview.content[:200]);self.assertEqual(preview['Content-Type'],'application/pdf')
        self.assertEqual(len(self.archive.records()),1);self.assertFalse((self.archive.path/'artifacts').exists())
        self.assertEqual(preview.content,render_pdf(self.source))
        saved=self.edit().json()['state']['manuscript']
        self.assertEqual(fingerprint(preview.content),saved['sha256'])

    def test_comment_validation_and_invalid_source_never_create_a_branch(self):
        for change in ({'note':''},{'note':' '*5},{'document':{**self.source,'body':''}},{'document':{**self.source,'format':'unknown'}},{'document':{**self.source,'body':'a'*100001}},{'document':{**self.source,'body':'text\x00text'}},{'new_branch':'review/injected'},{'new_branch':'../unsafe'}):
            r=self.edit(**change);self.assertEqual(r.status_code,400,r.content)
        self.assertEqual(len(self.archive.records()),1)

    def test_reviewers_cannot_edit_or_preview_and_agents_publish_attributed_work(self):
        self.assertEqual(self.edit(self.reviewer).status_code,403)
        self.assertEqual(self.reviewer.post(self.url+'edit/preview/',self.envelope(),format='json').status_code,403)
        saved=self.edit(self.agents[0]).json();self.assertEqual(saved['actor']['label'],'EditorAgent (Alice)')
        self.assertEqual(saved['branch'],'draft/alice')

    def test_stale_existing_branch_rejected_and_draft_can_fork_original_revision(self):
        first=self.edit().json();doc={**self.source,'body':'A second independent draft.'}
        changed_response=self.client.post(self.url+'changes/',{'branch':first['branch'],'expected_head':first['id'],'note':'New content','command':{'type':'metadata','title':first['state']['title'],'description':'New evidence'}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(changed_response.status_code,200,changed_response.content)
        changed=changed_response.json()
        stale=self.edit(branch=first['branch'],expected_head=first['id'],new_branch=None,document=doc)
        self.assertEqual(stale.status_code,409);self.assertEqual(self.archive.head(first['branch'])['id'],changed['id'])
        fork=self.edit(branch=first['branch'],expected_head=first['id'],new_branch='draft/saved-stale',document=doc)
        self.assertEqual(fork.status_code,200,fork.content)
        self.assertEqual(fork.json()['parent'],first['id']);self.assertEqual(fork.json()['state']['manuscript']['source'],doc)
        self.assertEqual(self.archive.head(first['branch'])['id'],changed['id'])

    def test_retry_is_exactly_once_and_existing_name_cannot_be_overwritten(self):
        key=str(uuid4());first=self.edit(key=key)
        self.assertEqual(self.edit(key=key).json()['id'],first.json()['id'])
        self.assertEqual(len(self.archive.records()),2)
        self.assertEqual(self.edit(key=key,note='Different purpose').status_code,409)
        self.assertEqual(self.edit().status_code,409)
        self.assertEqual(self.edit(branch='draft/alice',expected_head=first.json()['id'],new_branch=None).status_code,400)

    def test_render_or_publication_failure_never_creates_empty_branch(self):
        with patch('workspace.editing.render_pdf',side_effect=ArchiveError('Build failed')):
            self.assertEqual(self.edit().status_code,400)
        with patch.object(Archive,'append',side_effect=OSError('Injected publication failure')):
            with self.assertRaises(OSError):self.edit()
        self.assertEqual(len(self.archive.records()),1)

    def test_source_and_git_survive_recovery(self):
        record=self.edit().json();bundle=self.archive.export()
        shutil.rmtree(self.archive.private/f'{self.pid}.git');self.archive.rebuild_git()
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored',PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            Archive.restore_bundle(bundle)
            restored=Archive(self.pid).head('draft/alice')
            self.assertEqual(restored,record)

    def test_markup_is_literal_data_and_never_fetches_images(self):
        source={**self.source,'body':'<img src="file:///etc/passwd" />\n\n<script>alert(1)</script>\n\n\\input{/etc/passwd}'}
        with patch('urllib.request.urlopen',side_effect=AssertionError('No external fetch permitted')):
            result=render_pdf(source)
        self.assertTrue(result.startswith(b'%PDF-'))

    def latex_source(self, body='A result: $E=mc^2$.'):
        return {'format':'latex','title':'Study of 50% & values', 'body': '\\documentclass{article}\n\\usepackage{amsmath,amssymb,geometry,graphicx,booktabs,hyperref}\n\\title{\\papertitle}\n\\author{}\\date{}\n\\begin{document}\n\\maketitle\n' + body + '\n\\end{document}'}

    def test_latex_preview_commit_git_and_rebuild_preserve_exact_source_and_pdf(self):
        source=self.latex_source()
        preview=self.client.post(self.url+'edit/preview/',self.envelope(document=source),format='json')
        self.assertEqual(preview.status_code,200,preview.content[:1000])
        self.assertEqual(len(self.archive.records()),1)
        # Independent repeat builds must be deterministic, not only cache hits.
        compile_latex.cache_clear()
        saved=self.edit(document=source)
        self.assertEqual(saved.status_code,200,saved.content)
        record=saved.json(); artifact=record['state']['manuscript']
        self.assertEqual(artifact['sha256'],fingerprint(preview.content))
        self.assertEqual(artifact['source'],source)
        self.assertEqual(artifact['build']['base_revision'],self.initial['id'])
        self.assertEqual(artifact['build']['pdf_sha256'],artifact['sha256'])
        self.assertTrue(artifact['build']['offline'])
        git_path=str(self.archive.private/f'{self.pid}.git')
        expected=manuscript_tex(source)
        self.assertEqual(subprocess.check_output(['git','--git-dir',git_path,'show',record['git_commit']+':manuscript.tex']),expected)
        shutil.rmtree(git_path);self.archive.rebuild_git()
        self.assertEqual(subprocess.check_output(['git','--git-dir',git_path,'show',record['git_commit']+':manuscript.tex']),expected)
        with override_settings(ARCHIVE_ROOT=Path(self.temp.name)/'restored',PRIVATE_ROOT=Path(self.temp.name)/'restored-private'):
            Archive.restore_bundle(self.archive.export())
            self.assertEqual(Archive(self.pid).head('draft/alice'),record)

    def test_latex_errors_keep_last_published_paper_and_create_no_new_branch(self):
        saved=self.edit().json()
        result=self.edit(new_branch='draft/invalid-latex',document=self.latex_source(r'\undefinedPaperCommand'))
        self.assertEqual(result.status_code,400)
        self.assertIn('Undefined control sequence',result.json()['detail'])
        self.assertEqual(len(self.archive.records()),2)
        self.assertEqual(self.archive.head('draft/alice'),saved)

    def test_revtex_preview_and_commit_compile_offline_with_identical_pdf(self):
        from django.conf import settings
        body = (Path(settings.BASE_DIR) / 'latex-bootstrap-revtex.tex').read_text()
        body = body.replace(r'\title{REVTeX installation check}', r'\title{\papertitle}')
        source = {'format': 'latex', 'title': 'Physics journal draft', 'body': body}
        compile_latex.cache_clear()
        self.addCleanup(compile_latex.cache_clear)
        with patch('workspace.latex.subprocess.Popen', wraps=subprocess.Popen) as launched:
            preview = self.client.post(self.url+'edit/preview/', self.envelope(document=source), format='json')
        self.assertEqual(preview.status_code, 200, preview.content[:1500])
        self.assertTrue(preview.content.startswith(b'%PDF-'))
        self.assertEqual(len(self.archive.records()), 1)
        compiler_calls = [call.args[0] for call in launched.call_args_list if call.args[0][0] == '/usr/bin/prlimit']
        self.assertEqual(len(compiler_calls), 1)
        for flag in ('--unshare-all', '--untrusted', '--only-cached'):
            self.assertIn(flag, compiler_calls[0])
        compile_latex.cache_clear()
        saved = self.edit(document=source)
        self.assertEqual(saved.status_code, 200, saved.content[:1500])
        artifact = saved.json()['state']['manuscript']
        self.assertEqual(artifact['source'], source)
        self.assertEqual(artifact['sha256'], fingerprint(preview.content))
        self.assertTrue(artifact['build']['offline'])

    def test_latex_preview_and_commit_work_with_private_server_umask(self):
        # Background launchers may use owner-only defaults for new files. The
        # compiler sandbox must work without changing the web server's defaults.
        previous_umask = os.umask(0o077)
        compile_latex.cache_clear()
        try:
            source = self.latex_source('A draft compiled with private server permissions.')
            preview = self.client.post(self.url+'edit/preview/', self.envelope(document=source), format='json')
            self.assertEqual(preview.status_code, 200, preview.content[:2000])
            self.assertTrue(preview.content.startswith(b'%PDF-'))
            self.assertEqual(len(self.archive.records()), 1)
            compile_latex.cache_clear()
            saved = self.edit(document=source)
            self.assertEqual(saved.status_code, 200, saved.content[:2000])
            self.assertEqual(saved.json()['state']['manuscript']['sha256'], fingerprint(preview.content))
            self.assertEqual(os.umask(0o077), 0o077)
        finally:
            os.umask(previous_umask)
            compile_latex.cache_clear()

    def test_successful_preview_cannot_authorize_invalid_source_on_any_branch(self):
        source = self.latex_source('A valid draft before an invalid edit.')
        saved = self.edit(document=source).json()
        before = {p: p.read_bytes() for p in self.archive.path.rglob('*') if p.is_file()}
        bad = self.latex_source(r'\undefinedPaperCommand')
        # Includes direct agent/API calls, root-owned agents and human root/master.
        for client, branch, head, new_branch in (
            (self.client, 'draft/alice', saved['id'], None),
            (self.agents[0], 'draft/alice', saved['id'], 'draft/invalid-agent'),
            (self.agents[1], 'draft/alice', saved['id'], 'draft/invalid-root-agent'),
            (self.root_client, 'master', self.initial['id'], None),
            (self.client, 'master', self.initial['id'], 'draft/invalid'),
        ):
            with self.subTest(branch=branch, new_branch=new_branch, client=client):
                preview = client.post(self.url+'edit/preview/', self.envelope(branch=branch, expected_head=head, document=source), format='json')
                self.assertEqual(preview.status_code, 200, preview.content[:200])
                result = self.edit(client, branch=branch, expected_head=head, new_branch=new_branch, document=bad)
                self.assertEqual(result.status_code, 400, result.content[:200])
                self.assertIn('Undefined control sequence', result.json()['detail'])
                self.assertEqual(self.archive.head(branch)['id'], head)
                self.assertEqual({p: p.read_bytes() for p in self.archive.path.rglob('*') if p.is_file()}, before)
        self.assertEqual(len(self.archive.records()), 2)

    def test_temporary_latex_preview_maps_preserved_source_lines_to_pages(self):
        body = '\n\n\\documentclass{article}\n\\begin{document}\nFirst page.\n\\newpage\nSecond page.\n\\newpage\nThird page.\n\\end{document}\n'
        source = {'format': 'latex', 'title': 'Two\nline title', 'body': body}
        preview = self.client.post(self.url+'edit/preview/', self.envelope(document=source, include_source_map=True), format='json')
        self.assertEqual(preview.status_code, 200, preview.content[:500])
        result = preview.json()
        pdf = base64.b64decode(result['pdf_base64'], validate=True)
        self.assertEqual(fingerprint(pdf), result['pdf_sha256'])
        self.assertEqual({p['line']: p['page'] for p in result['source_map']}, {5: 1, 7: 2, 9: 3})
        self.assertEqual(preview['Cache-Control'], 'private, no-store')
        self.assertEqual(len(self.archive.records()), 1)
        self.assertFalse((self.archive.path/'artifacts').exists())
        legacy = self.client.post(self.url+'edit/preview/', self.envelope(document=source), format='json')
        self.assertEqual(legacy.content, pdf)
        saved = self.edit(document=source).json()['state']['manuscript']
        self.assertEqual(saved['source'], source)
        self.assertEqual(saved['sha256'], result['pdf_sha256'])

    def test_markdown_preview_has_no_latex_source_map(self):
        preview = self.client.post(self.url+'edit/preview/', self.envelope(include_source_map=True), format='json')
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()['source_map'], [])
        self.assertTrue(base64.b64decode(preview.json()['pdf_base64']).startswith(b'%PDF-'))

    def test_latex_cannot_read_host_files_or_download_missing_packages(self):
        secret=Path(self.temp.name)/'private-fixture.tex';secret.write_text('HOST_SECRET_SENTINEL')
        for body in (r'\input{' + str(secret) + '}',r'\input{/proc/self/environ}',r'\input{../../etc/passwd}',r'\input{uninstalled-paper-package.sty}'):
            result=self.edit(document=self.latex_source(body))
            self.assertEqual(result.status_code,400,result.content[:200])
            self.assertNotIn('HOST_SECRET_SENTINEL',result.json()['detail'])
        self.assertEqual(len(self.archive.records()),1)

    def test_latex_shell_escape_cannot_create_a_host_file(self):
        target=Path(self.temp.name)/'shell-escape-must-not-run'
        source=self.latex_source(r'\immediate\write18{touch ' + str(target) + '} Harmless text.')
        response=self.client.post(self.url+'edit/preview/',self.envelope(document=source),format='json')
        self.assertIn(response.status_code,(200,400))
        self.assertFalse(target.exists())
        self.assertEqual(len(self.archive.records()),1)

    def test_latex_runaway_is_terminated_and_compiler_lock_is_released(self):
        with patch.dict('workspace.latex.LIMITS',wall_seconds=0.2):
            result=self.edit(document=self.latex_source(r'\loop\iftrue\repeat'))
        self.assertEqual(result.status_code,400)
        self.assertIn('time limit',result.json()['detail'])
        self.assertEqual(len(self.archive.records()),1)
        self.assertTrue(render_pdf(self.latex_source('Recovered from timeout.')).startswith(b'%PDF-'))

    def test_latex_compiler_unavailability_never_falls_back_to_source_execution(self):
        with patch('workspace.latex.ROOT',Path(self.temp.name)/'missing-compiler'):
            result=self.edit(document=self.latex_source('Missing compiler case.'))
        self.assertEqual(result.status_code,400)
        self.assertIn('not installed',result.json()['detail'])
        self.assertEqual(len(self.archive.records()),1)

    def test_only_human_root_completes_review_even_for_an_agent_owned_by_root(self):
        source=self.edit().json()
        proposal=self.client.post(self.url+'merges/',{'source_branch':source['branch'],'target_branch':'master','source_head':source['id'],'target_head':self.initial['id'],'note':'Please review the edited manuscript'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        path=self.url+'merges/'+proposal['proposal']['id']+'/'
        payload={'action':'complete','expected_review':proposal['id'],'expected_source':source['id'],'expected_target':self.initial['id'],'confirm_review':True,'note':'Root approved this manuscript'}
        for client in (self.client,*self.agents):
            self.assertEqual(client.post(path,payload,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code,403)
        accepted=self.root_client.post(path,payload,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(accepted.status_code,200,accepted.content)
        self.assertEqual(accepted.json()['state']['manuscript'],source['state']['manuscript'])
