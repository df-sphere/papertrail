import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .archive import Archive
from .auth import issue_agent
from .models import Membership
from .tests import RuntimeMixin


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ComparisonTests(RuntimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.root = User.objects.create_user(username='root', is_superuser=True)
        self.reviewer = User.objects.create_user(username='reader')
        self.outsider = User.objects.create_user(username='outsider')
        self.client = APIClient(); self.client.force_login(self.root)
        self.pid = str(uuid4()); self.url = f'/api/papers/{self.pid}/'
        self.initial = self.client.post('/api/papers/', {'id':self.pid,'title':'Original paper'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        self.archive = Archive(self.pid)
        Membership.objects.create(paper_id=self.pid, user=self.reviewer, role='reviewer')

    def edit(self, name, body, title='A manuscript'):
        response = self.client.post(self.url+'edit/', {'branch':'master','expected_head':self.initial['id'],'new_branch':name,
            'document':{'format':'markdown','title':title,'body':body},'description':'','note':'Edited '+name}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def compare(self, before, after, client=None):
        return (client or self.client).get(self.url+'compare/', {'from':before['id'],'to':after['id']})

    def test_diverged_commits_show_true_git_patch_and_readable_workspace_without_writes(self):
        a = self.edit('draft/one', 'Old line\n\nKept line', 'Original title')
        b = self.edit('draft/two', 'New line\n\nKept line', 'Revised title')
        retained = self.archive.export()
        response = self.compare(a,b)
        self.assertEqual(response.status_code,200,response.content)
        data = response.json()
        self.assertEqual(data['from']['id'],a['id']); self.assertEqual(data['to']['id'],b['id'])
        patches = {f['path']:f for f in data['files']}
        self.assertIn('-Old line',patches['manuscript.md']['patch']['text'])
        self.assertIn('+New line',patches['manuscript.md']['patch']['text'])
        self.assertIn(' Kept line',patches['manuscript.md']['patch']['text'])
        self.assertIn('-  "title": "Original title"',patches['workspace.json']['patch']['text'])
        self.assertIn('+  "title": "Revised title"',patches['workspace.json']['patch']['text'])
        actual = subprocess.check_output(['git','--git-dir',str(self.archive.private/f'{self.pid}.git'),'diff','--no-color','--no-renames',a['git_commit'],b['git_commit'],'--']).decode()
        self.assertEqual(data['raw_patch']['text'],actual)
        self.assertFalse(data['raw_patch']['truncated']); self.assertTrue(data['pdf_changed'])
        self.assertEqual(data['pdfs']['from']['sha256'],a['state']['manuscript']['sha256'])
        self.assertEqual(self.archive.export(),retained)
        self.assertEqual(response['Cache-Control'],'private, no-store')

    def test_same_revision_and_unchanged_branch_fork_have_no_content_diff(self):
        fork = self.client.post(self.url+'branches/', {'name':'same-files','base_commit':self.initial['id'],'from_branch':'master','expected_head':self.initial['id'],'note':'No content change'}, format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        for other in (self.initial,fork):
            data=self.compare(self.initial,other).json()
            self.assertEqual(data['files'],[]); self.assertEqual(data['raw_patch']['text'],'')
            self.assertFalse(data['pdf_changed'])

    def test_reverse_direction_swaps_added_and_removed_sources(self):
        source = self.edit('source', 'Content to add')
        forward = self.compare(self.initial,source).json()
        reverse = self.compare(source,self.initial).json()
        a=next(f for f in forward['files'] if f['path']=='manuscript.md')
        b=next(f for f in reverse['files'] if f['path']=='manuscript.md')
        self.assertEqual(a['status'],'A');self.assertEqual(b['status'],'D')
        self.assertIn('+Content to add',a['patch']['text']);self.assertIn('-Content to add',b['patch']['text'])
        self.assertEqual(reverse['pdfs']['from'],forward['pdfs']['to'])

    def test_reviewers_and_scoped_agents_can_compare_but_other_papers_are_inaccessible(self):
        reader=APIClient();reader.force_login(self.reviewer)
        self.assertEqual(self.compare(self.initial,self.initial,reader).status_code,200)
        _,token=issue_agent(self.root,'Allowed',[self.pid]);agent=APIClient();agent.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.compare(self.initial,self.initial,agent).status_code,200)
        _,token=issue_agent(self.root,'Wrong scope',[str(uuid4())]);agent.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.compare(self.initial,self.initial,agent).status_code,404)
        stranger=APIClient();stranger.force_login(self.outsider)
        self.assertEqual(self.compare(self.initial,self.initial,stranger).status_code,404)
        self.assertIn(self.compare(self.initial,self.initial,APIClient()).status_code,(401,403))
        other=self.client.post('/api/papers/',{'id':str(uuid4()),'title':'Other paper'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).json()
        self.assertEqual(self.compare(self.initial,other).status_code,404)

    def test_unknown_or_git_expression_arguments_are_rejected_before_git_runs(self):
        for value in (None,'HEAD','--output=/tmp/unsafe','master~1','../other.git','a'*64):
            with patch('workspace.comparing.subprocess.run',side_effect=AssertionError('Must not invoke Git')):
                response=self.client.get(self.url+'compare/',{'from':value or '', 'to':self.initial['id']})
            self.assertEqual(response.status_code,404)

    def test_missing_git_index_rebuilds_without_changing_common_history(self):
        source=self.edit('recover', 'Retained source')
        expected=self.compare(self.initial,source).json()
        retained=self.archive.export()
        shutil.rmtree(self.archive.private/f'{self.pid}.git')
        self.assertEqual(self.compare(self.initial,source).json(),expected)
        self.assertEqual(self.archive.export(),retained)

    def test_pdf_only_comparison_has_workspace_diff_and_both_published_artifacts(self):
        previous=self.initial
        uploaded=[]
        for text in (b'first',b'second'):
            response=self.client.post(self.url+'manuscript/',{'file':SimpleUploadedFile('paper.pdf',b'%PDF-1.4\n'+text+b'\n%%EOF'),'expected_head':previous['id'],'note':'Upload PDF'},format='multipart',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(response.status_code,200,response.content)
            previous=response.json();uploaded.append(previous)
        data=self.compare(*uploaded).json()
        self.assertTrue(data['pdf_changed']);self.assertEqual([f['path'] for f in data['files']],['workspace.json'])
        for artifact in data['pdfs'].values():
            self.assertEqual(self.client.get(self.url+'artifacts/'+artifact['sha256']+'/').status_code,200)

    def test_preview_limits_are_explicit_including_multibyte_source(self):
        source=self.edit('large', 'é'*500)
        with patch('workspace.comparing.PREVIEW_LIMIT',200):
            data=self.compare(self.initial,source).json()
        self.assertTrue(data['raw_patch']['truncated'])
        self.assertTrue(next(f for f in data['files'] if f['path']=='manuscript.md')['patch']['truncated'])

    def test_external_diff_configuration_is_never_executed(self):
        source=self.edit('safe', 'Source change')
        target=Path(self.temp.name)/'must-not-exist'
        hook=Path(self.temp.name)/'external-diff.sh'
        hook.write_text('#!/bin/sh\ntouch "'+str(target)+'"\n');hook.chmod(0o700)
        repo=str(self.archive.private/f'{self.pid}.git')
        subprocess.check_call(['git','--git-dir',repo,'config','diff.external',str(hook)])
        data=self.compare(self.initial,source)
        self.assertEqual(data.status_code,200,data.content);self.assertFalse(target.exists())
