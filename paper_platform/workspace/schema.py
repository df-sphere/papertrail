"""OpenAPI contract for the local collaboration and branch review surface."""
S={'type':'string'}
UUID={'type':'string','format':'uuid'}
def obj(properties,required=()):
    return {'type':'object','properties':properties,'required':list(required)}
def ref(name):return {'$ref':'#/components/schemas/'+name}
def body(schema):return {'required':True,'content':{'application/json':{'schema':schema}}}
def response(schema):return {'description':'Accepted result','content':{'application/json':{'schema':schema}}}
def operation(summary,schema=None,result=None,write=False):
    result={'summary':summary,'responses':{'200':response(result or {'type':'object'}),'400':{'description':'Invalid data'},'401':{'description':'Missing or revoked credential'},'403':{'description':'Operation not permitted'},'404':{'description':'Paper or record not accessible'},'409':{'description':'Stale head or conflicting idempotency key'}}}
    if schema:result['requestBody']=body(schema)
    if write:result['parameters']=[{'in':'header','name':'Idempotency-Key','required':True,'schema':UUID,'description':'Keep this UUID across retries of the same operation.'}]
    return result

metric=obj({**{k:S for k in ['name','unit','reference','group','aggregation','run_id']},'value':{'type':['number','null']}},['name','unit','reference','group','aggregation','run_id','value'])
def command(kind,properties,required=()):return obj({'type':{'const':kind},**properties},['type',*required])
commands=[command('metadata',{'title':S,'description':S},['title']),command('comment',{'body':S,'thread_id':UUID,'target':obj({'kind':{'enum':['paper','experiment','task','tab']},'id':S},['kind','id'])},['body']),command('resolve',{'id':UUID,'resolved':{'type':'boolean'}},['id','resolved']),command('task',{'id':UUID,'title':S,'owner':S,'status':{'enum':['open','in_progress','done']}},['title']),command('experiment',{'id':UUID,'title':S,'question':S,'summary':{'type':'string','maxLength':10000},'conclusions':{'type':'string','maxLength':10000},'tab_ids':{'type':'array','maxItems':40,'uniqueItems':True,'items':UUID},'scripts':{'type':'array','maxItems':10,'description':'Retained text; never executed. Combined UTF-8 content limit 200 KB.','items':obj({'name':{'type':'string','pattern':'^[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}$'},'content':{'type':'string','minLength':1,'maxLength':100000}},['name','content'])},'metrics':{'type':'array','maxItems':100,'items':ref('Metric')}}),command('delete',{'kind':{'enum':['comment','experiment']},'id':UUID,'reason':S},['kind','id','reason'])]
commands.extend([command('tab',{'id':UUID,'title':{'type':'string','maxLength':80},'description':{'type':'string','maxLength':10000}},['title']),command('tab_order',{'ids':{'type':'array','maxItems':40,'uniqueItems':True,'items':UUID}},['ids'])])
SCHEMA={
 'openapi':'3.1.0','info':{'title':'Papertrail API','version':'0.5.0','description':'Private single-host preview. Sessions require CSRF headers on writes. Agents use paper-scoped Bearer tokens. Only human root may append to master, complete a merge, delete records or resolve deletion/resurrection conflicts. Agents and editors work on branches and prepare merge reviews. Empty-paper creation establishes the initial master snapshot. Custom tabs, experiment evidence and all discussions are commit-scoped. Offline isolated LaTeX previews supported; no general execution or chatbot endpoints.'},
 'servers':[{'url':'/api'}],
 'security':[{'agentToken':[]},{'sessionCookie':[]}],
 'components':{'securitySchemes':{'agentToken':{'type':'http','scheme':'bearer'},'sessionCookie':{'type':'apiKey','in':'cookie','name':'sessionid'}},'schemas':{
  'Metric':metric,'Command':{'oneOf':commands},
  'Change':obj({'branch':{'type':'string','default':'master'},'expected_head':S,'note':S,'command':ref('Command')},['expected_head','note','command']),
  'ManuscriptSource':obj({'format':{'enum':['markdown','latex']},'title':{'type':'string','minLength':1,'maxLength':240},'body':{'type':'string','minLength':1,'maxLength':100000,'description':'Markdown text or complete single-file LaTeX document. LaTeX may use \\papertitle for the plain-text title; only cached standard packages, no external files/network/shell.'}},['format','title','body']),
  'PaperEdit':obj({'branch':S,'expected_head':S,'new_branch':{'type':['string','null'],'description':'Omit/null to append to selected branch. A new name forks the pinned base and saves edits in one record.'},'document':ref('ManuscriptSource'),'description':{'type':'string','maxLength':3000},'note':{'type':'string','minLength':1,'maxLength':1000}},['branch','expected_head','document','note']),
  'Actor':obj({'id':S,'kind':{'enum':['human','agent']},'label':S,'owner_id':S,'owner_name':S},['id','kind','label']),
  'State':obj({'title':S,'description':S,'synthetic':{'type':'boolean'},'manuscript':{'type':['object','null']},**{k:{'type':'object','additionalProperties':{'type':'object'}} for k in ['artifacts','experiments','tasks','threads','references','tabs']}},['title','description','synthetic','manuscript','artifacts','experiments','tasks','threads','references']),
  'Commit':obj({'id':S,'paper_id':UUID,'schema':{'enum':[1,2]},'sequence':{'type':'integer'},'branch':S,'branch_event':{'enum':['create','advance']},'parent':{'type':['string','null']},'parents':{'type':'array','items':S,'maxItems':3},'current_head':S,'current_branch':S,'branch_history':{'type':'array','items':S},'operation':S,'proposal':{'type':'object'},'merge':{'type':'object'},'fork':{'type':'object'},'git_commit':S,'actor':ref('Actor'),'created_at':{'type':'string','format':'date-time'},'note':S,'request_id':UUID,'request_hash':S,'state':ref('State')},['id','paper_id','sequence','parent','git_commit','actor','created_at','note','state']),
  'Export':obj({'schema':{'const':1},'paper_id':UUID,'records':{'type':'array','items':ref('Commit')},'artifacts':{'type':'object','additionalProperties':{'type':'string','contentEncoding':'base64'}}},['schema','paper_id','records','artifacts']),
 }},'paths':{}
}
paths=SCHEMA['paths']
paths['/session/']={'get':{**operation('Get current identity and CSRF token; explicitly enabled local demo may prefill only Alice credentials'),'security':[]}}
paths['/login/']={'post':{**operation('Human login; obtain CSRF token from session first',obj({'username':S,'password':S},['username','password'])),'security':[]}}
paths['/logout/']={'post':operation('Sign out of the current human session',obj({}))}
paths['/account/']={'patch':operation('Update human profile or password; password change revokes owned agent tokens',obj({'current_password':S,'password':S,'name':S},['current_password']))}
paths['/agents/']={'get':operation('List owned agents'),'post':operation('Create agent scoped to selected papers; token returned once',obj({'name':S,'paper_ids':{'type':'array','items':UUID}},['name','paper_ids']))}
paths['/agents/{agent_id}/revoke/']={'parameters':[{'in':'path','name':'agent_id','required':True,'schema':UUID}],'post':operation('Revoke an owned agent',obj({}))}
paths['/papers/']={'get':operation('List accessible papers'),'post':operation('Human creates an empty generic paper',obj({'id':UUID,'title':S,'description':S,'synthetic':{'type':'boolean'}},['id','title']),ref('Commit'),True)}
paths['/papers/']['post']['responses']['201']=paths['/papers/']['post']['responses'].pop('200')
paths['/agents/']['post']['responses']['201']=paths['/agents/']['post']['responses'].pop('200')
paths['/papers/{paper_id}/']={'get':operation('Read current workspace or one historical commit',result=ref('Commit'))}
paths['/papers/{paper_id}/']['get']['parameters']=[{'in':'query','name':'commit','schema':S,'description':'Must be reachable from the selected branch. Omit for current head.'},{'in':'query','name':'branch','schema':{'type':'string','default':'master'}}]
paths['/papers/{paper_id}/changes/']={'post':operation('Publish one validated change against an expected head',ref('Change'),ref('Commit'),True)}
paths['/papers/{paper_id}/history/']={'get':operation('Resumable activity feed: at most 100 commits, excluding state and request metadata')}
paths['/papers/{paper_id}/compare/']={'get':operation('Read Git/source/workspace differences between any two retained paper commits, regardless of branch or ancestry')}
paths['/papers/{paper_id}/compare/']['get']['parameters']=[{'in':'query','name':side,'required':True,'schema':{'type':'string','pattern':'^[a-f0-9]{64}$'},'description':'Full retained record ID; obtain from history. No Git revision expressions.'} for side in ('from','to')]
paths['/papers/{paper_id}/history/']['get']['parameters']=[{'in':'query','name':'after','schema':{'type':'integer','minimum':0}},{'in':'query','name':'branch','schema':S,'description':'Optional reachable-history filter; omit for the full graph and activity feed.'}]
paths['/papers/{paper_id}/branches/']={'get':operation('List reconstructed branch heads, including managed review branches'),'post':operation('Fork an official revision without changing its source branch',obj({'name':S,'base_commit':S,'from_branch':{'type':'string','default':'master'},'expected_head':S,'note':S},['name','base_commit','expected_head','note']),ref('Commit'),True)}
paths['/papers/{paper_id}/merges/']={'get':operation('List merge reviews with derived open/stale/merged/cancelled status'),'post':operation('Create a review branch pinned to source and target heads',obj({'source_branch':S,'target_branch':{'type':'string','default':'master'},'source_head':S,'target_head':S,'note':S},['source_branch','source_head','target_head','note']),ref('Commit'),True)}
paths['/papers/{paper_id}/merges/{proposal_id}/']={'get':operation('Inspect merged draft, conflicts, decisions, discussion and stale status'),'post':operation('Save a review action; complete requires human root and current pinned heads',obj({'action':{'enum':['resolve','comment','refresh','cancel','complete']},'expected_review':S,'note':S,'payload':obj({'conflict_id':S,'choice':{'enum':['target','source','custom']},'value':S,'reason':S,'body':S}),'expected_source':S,'expected_target':S,'confirm_review':{'type':'boolean'}},['action','expected_review','note']),ref('Commit'),True)}
for name in ('branches','merges'):
    post=paths[f'/papers/{{paper_id}}/{name}/']['post'];post['responses']['201']=post['responses'].pop('200')
paths['/papers/{paper_id}/members/']={'get':operation('Human owner lists paper memberships'),'post':operation('Human owner grants an existing account editor/reviewer membership',obj({'username':S,'role':{'enum':['editor','reviewer']}},['username','role']))}
paths['/papers/{paper_id}/export/']={'get':operation('Export retained history and referenced artifacts; excludes private security state',result=ref('Export'))}
upload=operation('Upload a versioned PDF up to 12 MB',result=ref('Commit'),write=True)
upload['requestBody']={'required':True,'content':{'multipart/form-data':{'schema':obj({'file':{'type':'string','format':'binary'},'branch':{'type':'string','default':'master'},'expected_head':S,'note':S},['file','expected_head','note'])}}}
paths['/papers/{paper_id}/manuscript/']={'post':upload}
paths['/papers/{paper_id}/edit/']={'post':operation('Commit edited text, generated PDF and required comment atomically; only human root may target master',ref('PaperEdit'),ref('Commit'),True)}
preview=operation('Render a private draft without publishing artifacts or history',obj({'branch':S,'expected_head':S,'document':ref('ManuscriptSource'),'include_source_map':{'type':'boolean','default':False,'description':'Return JSON with a base64 PDF and source-line/page associations instead of raw PDF bytes.'}},['branch','expected_head','document']))
preview['responses']['200']={'description':'Temporary draft; no publication. JSON only when include_source_map is true; otherwise PDF bytes.','content':{'application/pdf':{'schema':{'type':'string','format':'binary'}},'application/json':{'schema':obj({'pdf_base64':{'type':'string','contentEncoding':'base64'},'pdf_sha256':{'type':'string','pattern':'^[a-f0-9]{64}$'},'source_map':{'type':'array','description':'Optional page map: one-based body source lines and PDF pages. Empty for Markdown or unavailable maps.','items':obj({'line':{'type':'integer','minimum':1},'page':{'type':'integer','minimum':1}},['line','page'])}},['pdf_base64','pdf_sha256','source_map'])}}}
paths['/papers/{paper_id}/edit/']['post']['responses']['400']['description']='Invalid draft or failed compilation; no commit, branch or artifact is added. A successful earlier preview never authorizes changed source.'
paths['/papers/{paper_id}/edit/preview/']={'post':preview}
paths['/papers/{paper_id}/artifacts/{digest}/']={'get':{'summary':'Read a published artifact under current paper permissions','parameters':[{'in':'path','name':'digest','required':True,'schema':{'type':'string','pattern':'^[a-f0-9]{64}$'}}],'responses':{'200':{'description':'Verified manuscript bytes','content':{'application/pdf':{'schema':{'type':'string','format':'binary'}}}}}}}
paths['/schema/']={'get':operation('This OpenAPI specification')}
for path,methods in paths.items():
    if '{paper_id}' in path:methods['parameters']=[{'in':'path','name':'paper_id','required':True,'schema':UUID}]
    if '{proposal_id}' in path:methods['parameters'].append({'in':'path','name':'proposal_id','required':True,'schema':UUID})
