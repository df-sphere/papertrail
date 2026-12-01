import hashlib
from uuid import uuid4
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .auth import issue_agent
from .models import AgentApproval, StagingCredential, StagingProposal, Agent
from .test_staging import StagingTestBase


class AgentPermissionTests(StagingTestBase):
    def grant(self, **permissions):
        self.agent.permissions = permissions
        self.agent.save()

    def test_default_agents_must_stage_content_and_human_publishes_it(self):
        from .agent_permissions import effective
        self.assertEqual(self.agent.permissions, {})
        self.assertEqual(effective(self.agent)['publish'], 'approval')
        draft = self.saved(self.create(review=False), [{'type': 'metadata', 'title': 'Human review first'}])
        self.assertTrue(draft['review_required'])
        self.assertEqual(self.archive.head()['id'], self.first['id'])
        self.assertEqual(self.published(draft, self.bot).status_code, 403)
        direct = self.bot.post(f'/api/papers/{self.pid}/changes/', {'branch': 'master',
            'expected_head': self.first['id'], 'note': 'Bypass', 'command': {'type': 'metadata', 'title': 'Bypass'}},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(direct.status_code, 403)
        ready = self.action(draft, 'submit').json()
        self.assertEqual(self.published(ready).status_code, 200)
        self.assertEqual(self.archive.head()['actor']['kind'], 'human')

    def test_only_owner_enables_commits_and_unsetting_it_restores_review(self):
        path = f'/api/agents/{self.agent.pk}/permissions/'
        self.assertEqual(self.client.get(path).json()['permissions']['publish'], 'approval')
        self.assertEqual(self.bot.patch(path, {'permissions': {'publish': 'allowed'}}, format='json').status_code, 403)
        self.assertEqual(self.other.patch(path, {'permissions': {'publish': 'allowed'}}, format='json').status_code, 404)
        changed = self.client.patch(path, {'permissions': {'publish': 'allowed'}}, format='json')
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.client.get(path).json()['permissions']['publish'], 'allowed')
        # Explicit review for a task still wins over account-level permission.
        self.assertTrue(self.create(review=True)['review_required'])
        self.assertFalse(self.create(review=False)['review_required'])
        self.client.patch(path, {'permissions': {}}, format='json')
        self.assertEqual(self.client.get(path).json()['permissions']['publish'], 'approval')

    def test_delegated_agent_cannot_gain_implicit_or_excess_commit_permission(self):
        from .agent_permissions import effective
        child, _ = issue_agent(self.root, 'Child', [self.pid])
        child.parent = self.agent
        child.permissions = {'publish': 'allowed'}
        child.save()
        self.assertEqual(effective(child)['publish'], 'approval')
        self.grant(publish='allowed')
        child.refresh_from_db()
        self.assertEqual(effective(child)['publish'], 'allowed')
        child.permissions = {}; child.save()
        self.assertEqual(effective(child)['publish'], 'approval')

    def test_scoped_review_credential_cannot_write_outside_task_or_publish(self):
        row = self.create()
        issued = self.bot.post(self.url + row['id'] + '/credential/', {}, format='json')
        self.assertEqual(issued.status_code, 201, issued.content)
        token = issued.json()['token']
        self.assertTrue(StagingCredential.objects.filter(token_hash=hashlib.sha256(token.encode()).hexdigest()).exists())
        task = APIClient(); task.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        sibling = self.create()
        for path, body in (
            (f'/api/papers/{self.pid}/changes/', {'branch': 'master', 'expected_head': self.first['id'], 'note':'escape', 'command':{'type':'metadata','title':'Escape'}}),
            (self.url + sibling['id'] + '/', {'action':'save','expected_revision':1,'commands':[{'type':'metadata','title':'Escape'}]}),
            ('/api/agents/', {'name':'Escape', 'paper_ids':[self.pid]}),
            (self.url + row['id'] + '/', {'action':'publish','expected_revision':row['revision'],'confirmed':True}),
        ):
            response = task.post(path, body, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(response.status_code, 403, response.content)
        saved = self.action(row, 'save', client=task, commands=[{'type':'metadata','title':'Scoped draft'}])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(self.archive.head()['id'], self.first['id'])
        self.agent.active=False;self.agent.save()
        self.assertEqual(task.get(self.url + row['id'] + '/').status_code,401)

    def test_exact_action_approval_no_self_approval_replay_or_secret_retention(self):
        self.grant(users='approval')
        key = str(uuid4())
        body = {'username':'new_reviewer','password':'Synthetic-secret-31-example','name':'New Reviewer'}
        request = lambda payload=body, **headers: self.bot.post('/api/users/', payload, format='json', HTTP_IDEMPOTENCY_KEY=key, **headers)
        blocked = request()
        self.assertEqual(blocked.status_code,403,blocked.content)
        identity = blocked.json()['approval_id']
        row = AgentApproval.objects.get(pk=identity)
        self.assertNotIn(body['password'], str(row.display))
        self.assertEqual(self.bot.post(f'/api/approvals/{identity}/', {'action':'approve'}, format='json').status_code,403)
        self.assertEqual(self.other.post(f'/api/approvals/{identity}/', {'action':'approve'}, format='json').status_code,404)
        self.assertEqual(self.client.post(f'/api/approvals/{identity}/', {'action':'approve'}, format='json').status_code,200)
        self.assertEqual(request({**body,'username':'different'}, HTTP_X_PAPERTRAIL_APPROVAL=identity).status_code,403)
        accepted = request(HTTP_X_PAPERTRAIL_APPROVAL=identity)
        self.assertEqual(accepted.status_code,201,accepted.content)
        self.assertEqual(request(HTTP_X_PAPERTRAIL_APPROVAL=identity).status_code,409)
        row.refresh_from_db(); self.assertEqual(row.status,'completed')
        self.assertNotIn(body['password'],str(row.response))

    def test_allowed_grants_are_bounded_by_current_owner_privileges(self):
        self.grant(users='allowed', account='allowed')
        created=self.bot.post('/api/users/',{'username':'direct_user','password':'Another-synthetic-test-89'},format='json')
        self.assertEqual(created.status_code,201,created.content)
        preferences=self.bot.patch('/api/account/preferences/',{'darkMode':True},format='json')
        self.assertEqual(preferences.status_code,200,preferences.content)
        agent,token=issue_agent(self.alice,'Not root',[self.pid]);agent.permissions={'users':'allowed'};agent.save()
        caller=APIClient();caller.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(caller.post('/api/users/',{'username':'not_allowed','password':'Another-synthetic-test-89'},format='json').status_code,403)
        self.grant(users='disabled')
        self.assertEqual(self.bot.post('/api/users/',{'username':'also_not','password':'Another-synthetic-test-89'},format='json').status_code,403)

    def test_child_credentials_cannot_escalate_or_outlive_parent(self):
        self.grant(agents='allowed',publish='approval',content='allowed',comments='disabled')
        response=self.bot.post('/api/agents/',{'name':'Child','paper_ids':[self.pid],'never_expires':True},format='json')
        self.assertEqual(response.status_code,201,response.content)
        child=Agent.objects.get(pk=response.json()['id'])
        self.assertEqual(child.parent_id,self.agent.pk)
        self.assertEqual(child.expires_at,self.agent.expires_at)
        caller=APIClient();caller.credentials(HTTP_AUTHORIZATION='Bearer '+response.json()['token'])
        caps=caller.get('/api/capabilities/').json()['permissions']
        self.assertEqual(caps['publish'],'approval');self.assertEqual(caps['comments'],'disabled')
        self.assertEqual(caller.post('/api/agents/',{'name':'Grandchild','paper_ids':[self.pid]},format='json').status_code,403)
        self.grant(agents='allowed',content='disabled')
        self.assertEqual(caller.get('/api/capabilities/').json()['permissions']['content'],'disabled')
        self.agent.active=False;self.agent.save()
        self.assertEqual(caller.get('/api/papers/').status_code,401)

    def test_permissions_changed_after_approval_are_rechecked(self):
        self.grant(account='approval')
        body={'darkMode':True};key=str(uuid4())
        waiting=self.bot.patch('/api/account/preferences/',body,format='json',HTTP_IDEMPOTENCY_KEY=key)
        identity=waiting.json()['approval_id']
        self.client.post(f'/api/approvals/{identity}/',{'action':'approve'},format='json')
        self.grant(account='disabled')
        denied=self.bot.patch('/api/account/preferences/',body,format='json',HTTP_IDEMPOTENCY_KEY=key,HTTP_X_PAPERTRAIL_APPROVAL=identity)
        self.assertEqual(denied.status_code,403)
        self.assertEqual(AgentApproval.objects.get(pk=identity).status,'failed')

    def test_history_retains_exact_saved_revision(self):
        row=self.create(); first=row['revision']
        updated=self.saved(row,[{'type':'metadata','title':'Next draft'}])
        old=self.client.get(self.url+row['id']+'/?revision='+str(first))
        self.assertEqual(old.status_code,200)
        self.assertEqual(old.json()['state']['title'],'Original')
        self.assertTrue(old.json()['historical']);self.assertFalse(old.json()['can_edit'])
        self.assertEqual(updated['state']['title'],'Next draft')

    def test_explicit_root_deletion_and_merge_grants_preserve_agent_attribution(self):
        self.grant(publish='allowed', deletions='allowed',merges='allowed')
        def post(path, body):
            return self.bot.post(f'/api/papers/{self.pid}/'+path,body,format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        experiment=post('changes/',{'expected_head':self.first['id'],'note':'Fixture','command':{'type':'experiment','title':'Evidence','question':'Synthetic'}})
        self.assertEqual(experiment.status_code,200,experiment.content)
        record=experiment.json();eid=next(iter(record['state']['experiments']))
        deleted=post('changes/',{'expected_head':record['id'],'note':'Remove fixture','command':{'type':'delete','kind':'experiment','id':eid,'reason':'Synthetic removal'}})
        self.assertEqual(deleted.status_code,200,deleted.content)
        self.assertEqual(deleted.json()['state']['experiments'][eid]['deleted']['actor']['kind'],'agent')
        head=deleted.json()['id']
        fork=post('branches/',{'name':'agent-merge','from_branch':'master','base_commit':head,'expected_head':head,'note':'Fixture fork'})
        self.assertEqual(fork.status_code,201,fork.content)
        change=post('changes/',{'branch':'agent-merge','expected_head':fork.json()['id'],'note':'Update','command':{'type':'metadata','title':'Merged by authorized agent'}})
        self.assertEqual(change.status_code,200,change.content)
        proposal=post('merges/',{'source_branch':'agent-merge','target_branch':'master','source_head':change.json()['id'],'target_head':head,'note':'Merge review'})
        self.assertEqual(proposal.status_code,201,proposal.content)
        p=proposal.json()
        completed=post('merges/'+p['proposal']['id']+'/',{'action':'complete','expected_review':p['id'],'expected_source':change.json()['id'],'expected_target':head,'confirm_review':True,'note':'Authorized merge'})
        self.assertEqual(completed.status_code,200,completed.content)
        self.assertEqual(completed.json()['actor']['kind'],'agent')

    def test_merge_grant_cannot_bypass_disabled_or_revoked_deletion_grant(self):
        self.grant(publish='allowed', merges='allowed', conflicts='allowed')
        def post(client, path, body):
            return client.post(f'/api/papers/{self.pid}/'+path, body, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        made = post(self.client, 'changes/', {'expected_head': self.first['id'], 'note': 'Fixture',
            'command': {'type': 'experiment', 'title': 'Control', 'question': 'Synthetic'}}).json()
        eid = next(iter(made['state']['experiments']))
        fork = post(self.client, 'branches/', {'name': 'removal', 'from_branch': 'master',
            'base_commit': made['id'], 'expected_head': made['id'], 'note': 'Fixture fork'}).json()
        source = post(self.client, 'changes/', {'branch': 'removal', 'expected_head': fork['id'],
            'note': 'Remove control', 'command': {'type': 'delete', 'kind': 'experiment', 'id': eid, 'reason': 'Fixture'}}).json()
        proposal = post(self.bot, 'merges/', {'source_branch': 'removal', 'target_branch': 'master',
            'source_head': source['id'], 'target_head': made['id'], 'note': 'Review removal'}).json()
        path = 'merges/' + proposal['proposal']['id'] + '/'
        detail = self.bot.get(f'/api/papers/{self.pid}/'+path).json()
        conflict = next(c for c in detail['conflicts'] if c['root_required'])
        body = {'action': 'resolve', 'expected_review': proposal['id'], 'note': 'Choose removal',
            'payload': {'conflict_id': conflict['id'], 'choice': 'source', 'reason': 'Reviewed'}}
        self.assertEqual(post(self.bot, path, body).status_code, 403)
        self.grant(publish='allowed', merges='allowed', deletions='allowed', conflicts='allowed')
        resolved = post(self.bot, path, body)
        self.assertEqual(resolved.status_code, 200, resolved.content)
        body = {'action': 'complete', 'expected_review': resolved.json()['id'], 'expected_source': source['id'],
            'expected_target': made['id'], 'confirm_review': True, 'note': 'Publish reviewed removal'}
        self.grant(publish='allowed', merges='allowed', conflicts='allowed')
        self.assertEqual(post(self.bot, path, body).status_code, 403)
        self.assertEqual(self.archive.head()['id'], made['id'])
        self.grant(publish='allowed', merges='allowed', deletions='allowed', conflicts='allowed')
        accepted = post(self.bot, path, body)
        self.assertEqual(accepted.status_code, 200, accepted.content)

    def test_json_pdf_upload_and_staged_pdf_use_same_validation(self):
        self.grant(publish='allowed')
        import base64
        from .editing import render_pdf
        pdf=render_pdf({'format':'markdown','title':'Uploaded','body':'Synthetic PDF'},True)
        encoded=base64.b64encode(pdf).decode()
        row=self.saved(self.create(),[{'type':'manuscript','pdf_base64':encoded,'name':'uploaded.pdf'}])
        self.assertEqual(self.archive.head()['id'],self.first['id'])
        ready=self.action(row,'submit');self.assertEqual(ready.status_code,200,ready.content)
        published=self.published(ready.json());self.assertEqual(published.status_code,200,published.content)
        response=self.bot.post(f'/api/papers/{self.pid}/manuscript/',{'expected_head':self.archive.head()['id'],'pdf_base64':encoded,'note':'JSON upload'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.bot.post(f'/api/papers/{self.pid}/manuscript/',{'expected_head':self.archive.head()['id'],'pdf_base64':'not base64','note':'Invalid'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code,400)

    def test_staged_evidence_is_retained_but_unpublished_and_membership_checked(self):
        import base64, io
        from PIL import Image
        from .archive import fingerprint
        image=io.BytesIO();Image.new('RGB',(8,8),'blue').save(image,format='PNG')
        files=[('figure.png',image.getvalue()),('plot.py',b'print("synthetic fixture")\n'),('data.csv',b'x,y\n1,2\n')]
        uploads=[{'sha256':fingerprint(data),'content_base64':base64.b64encode(data).decode()} for _,data in files]
        refs=[{'name':name,'sha256':fingerprint(data)} for name,data in files]
        recipe=str(uuid4());sub=str(uuid4());chart=str(uuid4())
        evidence={'subsections':[{'id':sub,'title':'Synthetic result','charts':[{'id':chart,'title':'Figure','figure':refs[0],'reproduction_id':recipe}]}], 'reproductions':{recipe:{'title':'Recipe','command':'python plot.py','environment':'Python','files':[{**refs[1],'role':'script'},{**refs[2],'role':'input'}]}}}
        row=self.saved(self.create(),[{'type':'experiment','title':'Evidence package','question':'Fixture','evidence':evidence,'uploads':uploads}])
        digest=refs[0]['sha256']
        public=f'/api/papers/{self.pid}/artifacts/{digest}/'
        draft=self.url+row['id']+f'/artifacts/{digest}/?revision={row["revision"]}'
        self.assertEqual(self.client.get(public).status_code,404)
        self.assertEqual(self.other.get(draft).status_code,200)
        self.assertEqual(self.other.get(self.url+row['id']+f'/artifacts/{digest}/?revision=1').status_code,404)
        from .models import Membership
        Membership.objects.filter(paper_id=self.pid,user=self.alice).delete()
        self.assertEqual(self.other.get(draft).status_code,404)
        submitted=self.action(row,'submit');self.assertEqual(submitted.status_code,200,submitted.content)
        result=self.published(submitted.json());self.assertEqual(result.status_code,200,result.content)
        self.assertEqual(self.client.get(public).content,image.getvalue())
