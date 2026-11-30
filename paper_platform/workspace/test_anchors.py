import copy
from uuid import uuid4

from rest_framework.test import APIClient

from .archive import ArchiveError, canonical, fingerprint
from .discussions import export, validate_export
from .test_staging import StagingTestBase


class AnchoredDiscussionTests(StagingTestBase):
    def setUp(self):
        super().setUp()
        self.base=f'/api/papers/{self.pid}/'
        self.current=self.paper('Results','Our method improves accuracy by 15%.')
        self.anchor={'kind':'text','page':1,'rects':[{'x':.1,'y':.2,'width':.6,'height':.02}],
                     'quote':'improves accuracy by 15%','prefix':'Our method ','suffix':'.'}

    def paper(self,title,body):
        response=self.client.post(f'/api/papers/{self.pid}/edit/',{'branch':'master','expected_head':self.archive.head()['id'],
            'note':'Manuscript fixture','document':{'format':'markdown','title':title,'body':body}},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,200,response.content);return response.json()

    def comment(self,command,client=None,commit=None,key=None,branch='master'):
        return (client or self.other).post(self.base+'discussions/',{'branch':branch,'commit_id':commit or self.current['id'],'command':command},
            format='json',HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def anchored(self,client=None,key=None):
        response=self.comment({'type':'comment','body':'Specify the baseline','anchor':self.anchor,
            'recipient':{'kind':'user','id':f'human:{self.alice.pk}'}},client,key=key)
        self.assertEqual(response.status_code,200,response.content);return response.json()['event']['thread']

    def read(self,commit=None,branch='master'):
        response=self.other.get(self.base+'discussions/',{'branch':branch,**({'commit':commit} if commit else {})})
        self.assertEqual(response.status_code,200,response.content);return response.json()['threads']

    def test_every_participant_can_annotate_master_without_advancing_content(self):
        before=self.archive.export()
        for client in (self.client,self.other,self.bot):
            row=self.anchored(client)
            self.assertEqual(row['anchor']['commit_id'],self.current['id'])
            self.assertEqual(row['anchor']['paper_version'],self.current['state']['manuscript']['sha256'])
            self.assertEqual(row['target']['kind'],'paper')
        self.assertEqual(self.archive.export(),before)
        items=self.other.get(self.base+'pending/').json()['items']
        self.assertEqual(len(items),3);self.assertTrue(all(item['anchor']['quote']==self.anchor['quote'] for item in items))

    def test_original_and_history_survive_changed_paper_reattachment_and_resolution(self):
        row=self.anchored();original=copy.deepcopy(row['anchor'])
        later=self.paper('Revised results','The new result is more accurate.')
        old=self.read()[row['id']]
        self.assertFalse(old['resolved']);self.assertEqual(old['display_anchor'],original)
        area={'kind':'area','page':1,'rects':[{'x':.2,'y':.3,'width':.3,'height':.1}]}
        body={'type':'reanchor','id':row['id'],'expected_version':old['version'],'anchor':area}
        key=str(uuid4());response=self.comment(body,commit=later['id'],key=key)
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.comment(body,commit=later['id'],key=key).json()['event'],response.json()['event'])
        self.assertEqual(self.comment(body,commit=later['id']).status_code,409)
        now=self.read()[row['id']]
        self.assertEqual(now['anchor'],original);self.assertEqual(now['display_anchor']['commit_id'],later['id'])
        self.assertEqual(len(now['anchor_updates']),1);self.assertFalse(now['resolved'])
        self.assertEqual(self.read(self.current['id'])[row['id']]['display_anchor'],original)
        resolved=self.comment({'type':'resolve','id':row['id'],'resolved':True,'expected_version':now['version']},commit=later['id'])
        self.assertEqual(resolved.status_code,200,resolved.content)
        self.assertEqual(self.read()[row['id']]['anchor'],original)
        self.assertEqual(self.archive.head()['id'],later['id'])
        validate_export(export(self.archive),self.archive.records())

    def test_invalid_and_spoofed_locations_never_create_a_comment(self):
        malformed=[{**self.anchor,'page':True},{**self.anchor,'page':10001},{**self.anchor,'quote':''},
            {**self.anchor,'paper_version':'spoof'},{**self.anchor,'commit_id':self.first['id']},
            {**self.anchor,'rects':[]},{**self.anchor,'rects':[{'x':.9,'y':.1,'width':.2,'height':.1}]},
            {**self.anchor,'rects':[{'x':0,'y':0,'width':True,'height':.1}]},
            {**self.anchor,'prefix':'x'*201}]
        for value in malformed:
            response=self.comment({'type':'comment','body':'Invalid','anchor':value})
            self.assertEqual(response.status_code,400,response.content)
        response=self.comment({'type':'comment','body':'No PDF','anchor':self.anchor},commit=self.first['id'])
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.read(),{})

    def test_replies_cannot_replace_locations_and_other_targets_reject_anchors(self):
        row=self.anchored()
        self.assertEqual(self.comment({'type':'comment','thread_id':row['id'],'body':'Replace','anchor':self.anchor}).status_code,400)
        self.assertEqual(self.comment({'type':'comment','body':'Tab','target':{'kind':'tab','id':'experiments'},'anchor':self.anchor}).status_code,400)
        response=self.comment({'type':'comment','thread_id':row['id'],'body':'Reply'})
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.read()[row['id']]['anchor'],row['anchor'])

    def test_agent_scope_and_comments_grant_apply_to_reattachment(self):
        row=self.anchored();version=self.read()[row['id']]['version']
        body={'type':'reanchor','id':row['id'],'expected_version':version,'anchor':self.anchor}
        self.agent.permissions={'comments':'disabled'};self.agent.save()
        self.assertEqual(self.comment(body,self.bot).status_code,403)
        self.agent.permissions={};self.agent.paper_ids=[];self.agent.save()
        self.assertEqual(self.comment(body,self.bot).status_code,404)
        csrf=APIClient(enforce_csrf_checks=True);csrf.force_login(self.alice)
        self.assertEqual(self.comment(body,csrf).status_code,403)

    def test_backup_validation_rejects_forged_pdf_and_rewritten_original_location(self):
        row=self.anchored()
        self.comment({'type':'comment','thread_id':row['id'],'body':'Reply'})
        for corrupt in ('paper_version','quote'):
            bundle=copy.deepcopy(export(self.archive));event=bundle['events'][-1]
            event['thread']['anchor'][corrupt]='changed'
            event['hash']=fingerprint(canonical({k:v for k,v in event.items() if k!='hash'}))
            with self.assertRaises(ArchiveError):validate_export(bundle,self.archive.records())

    def test_attachment_on_another_branch_does_not_replace_current_branch_location(self):
        row=self.anchored();base=self.current['id']
        fork=self.other.post(self.base+'branches/',{'name':'alice/work','from_branch':'master','base_commit':base,'expected_head':base,'note':'Work'},format='json',HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(fork.status_code,201,fork.content)
        version=self.read()[row['id']]['version']
        response=self.comment({'type':'reanchor','id':row['id'],'expected_version':version,'anchor':{**self.anchor,'page':2}},commit=fork.json()['id'],branch='alice/work')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.read()[row['id']]['display_anchor']['page'],1)
        self.assertEqual(self.read(branch='alice/work')[row['id']]['display_anchor']['page'],2)
