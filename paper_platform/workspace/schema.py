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
paper_page = obj({'page':{'type':'integer','minimum':1,'maximum':10000,'description':'One-based PDF page containing the section. The website checks the actual page count.'}},['page'])
next(c for c in commands if c['properties']['type']['const']=='tab')['properties']['paper_link'] = {'oneOf':[{'type':'null'},paper_page],'description':'Omit to preserve the current link, null to clear, or supply page to bind to the manuscript at expected_head. The server supplies the retained commit and PDF fingerprint.'}
commands.extend([command('tab_remove',{'id':UUID},['id']),command('tab_experiments',{'id':UUID,'experiment_ids':{'type':'array','uniqueItems':True,'items':UUID}},['id','experiment_ids'])])
recipient_choice=obj({'kind':{'enum':['general','user','agent']},'id':{'type':'string','description':'For users/agents, copy the stable ID from participants. Omit for General.'}},['kind'])
commands[1]['properties']['recipient']={**recipient_choice,'description':'Omit for General, including replies. All comments remain visible to all paper participants. Names are resolved by the server and retained in the comment database.'}
recipient_snapshot=obj({'kind':{'enum':['general','user','agent']},'id':S,'label':S,'username':S,'name':S,'owner_username':S},['kind','label'])
file_reference=obj({'sha256':{'type':'string','pattern':'^[a-f0-9]{64}$'},'name':{'type':'string','pattern':'^[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}$'},'media_type':S,'size':{'type':'integer','minimum':1}},['sha256','name'])
reproduction_file=obj({**file_reference['properties'],'role':{'enum':['script','input']}},['sha256','name','role'])
reproduction=obj({'title':S,'command':S,'environment':S,'parameters':S,'files':{'type':'array','maxItems':20,'items':reproduction_file},'references':{'type':'array','maxItems':10,'items':obj({'location':S,'description':S,'sha256':file_reference['properties']['sha256']},['location','description','sha256'])}},['title','command','environment','files'])
chart=obj({'id':UUID,'title':S,'explanation':S,'figure':ref('EvidenceFile'),'reproduction_id':UUID},['id','title','figure','reproduction_id'])
table=obj({'id':UUID,'title':S,'explanation':S,'columns':{'type':'array','minItems':1,'maxItems':20,'items':obj({'name':{'type':'string','minLength':1,'maxLength':120},'unit':{'type':'string','maxLength':80}},['name'])},'rows':{'type':'array','minItems':1,'maxItems':200,'items':{'type':'array','minItems':1,'maxItems':20,'items':{'type':'string','maxLength':2000}}},'source':{'anyOf':[{'type':'null'},obj({'name':file_reference['properties']['name'],'csv':{'type':'string','maxLength':128000,'description':'Original UTF-8 CSV, at most 128 KB. Retained after cell edits; first row is headers.'},'kind':{'enum':['imported','generated']}},['name','csv','kind'])]},'reproduction_id':{'type':'string','description':'Recipe UUID, or empty for manual/supplied data. Required for a generated import.'}},['id','title','columns','rows'])
evidence=obj({'subsections':{'type':'array','maxItems':30,'items':obj({'id':UUID,'title':S,'explanation':S,'charts':{'type':'array','maxItems':20,'items':ref('Chart')},'tables':{'type':'array','maxItems':10,'items':ref('Table')}},['id','title','charts'])},'reproductions':{'type':'object','maxProperties':20,'additionalProperties':ref('Reproduction')}},['subsections','reproductions'])
experiment_command=next(c for c in commands if c['properties']['type']['const']=='experiment')
experiment_command['properties']['evidence']=ref('Evidence')
experiment_draft=obj({key:value for key,value in experiment_command['properties'].items() if key!='type'})
SCHEMA={
 'openapi':'3.1.0','info':{'title':'Papertrail API','version':'0.8.0','description':'Private single-host preview. Sessions require CSRF headers on writes. Agents use paper-scoped Bearer tokens. Only human root may append to master, complete a merge, delete records or resolve deletion/resurrection conflicts. Agents and editors work on branches and prepare merge reviews. Empty-paper creation establishes the initial master snapshot. Paper, tabs, experiments, charts, tables, files, comments and recipient identities share each committed snapshot. General and directed comments are visible to all paper participants. Offline isolated LaTeX previews supported; uploaded scripts are never executed. No general execution or chatbot endpoints.'},
 'servers':[{'url':'/api'}],
 'security':[{'agentToken':[]},{'sessionCookie':[]}],
 'components':{'securitySchemes':{'agentToken':{'type':'http','scheme':'bearer'},'sessionCookie':{'type':'apiKey','in':'cookie','name':'sessionid'}},'schemas':{
  'Metric':metric,'Command':{'oneOf':commands},
  'EvidenceFile':file_reference,'Reproduction':reproduction,'Chart':chart,'Table':table,'Evidence':evidence,'ExperimentDraft':experiment_draft,
  'ExperimentEdit':obj({'branch':S,'expected_head':S,'note':S,'experiment':ref('ExperimentDraft'),'uploads':{'type':'array','maxItems':40,'description':'At most 4 MB per decoded file and 8 MB combined; at most 40 distinct evidence files per experiment. All new files are validated before one commit is accepted.','items':obj({'sha256':file_reference['properties']['sha256'],'content_base64':{'type':'string','contentEncoding':'base64'}},['sha256','content_base64'])}},['branch','expected_head','note','experiment']),
  'Change':obj({'branch':{'type':'string','default':'master'},'expected_head':S,'note':S,'command':ref('Command')},['expected_head','note','command']),
  'ManuscriptSource':obj({'format':{'enum':['markdown','latex']},'title':{'type':'string','minLength':1,'maxLength':240},'body':{'type':'string','minLength':1,'maxLength':100000,'description':'Markdown text or complete single-file LaTeX document. LaTeX may use \\papertitle for the plain-text title; only cached standard packages, no external files/network/shell.'}},['format','title','body']),
  'PaperEdit':obj({'branch':S,'expected_head':S,'new_branch':{'type':['string','null'],'description':'Omit/null to append to selected branch. A new name forks the pinned base and saves edits in one record.'},'document':ref('ManuscriptSource'),'description':{'type':'string','maxLength':3000},'note':{'type':'string','minLength':1,'maxLength':1000}},['branch','expected_head','document','note']),
  'Actor':obj({'id':S,'kind':{'enum':['human','agent']},'label':S,'username':S,'name':S,'owner_username':S,'owner_id':S,'owner_name':S},['id','kind','label']),
  'Recipient':recipient_snapshot,
  'Comment':obj({'id':UUID,'body':S,'actor':ref('Actor'),'recipient':ref('Recipient'),'created_at':{'type':'string','format':'date-time'}},['id','body','actor','created_at']),
  'State':obj({'title':S,'description':S,'synthetic':{'type':'boolean'},'manuscript':{'type':['object','null']},**{k:{'type':'object','additionalProperties':{'type':'object'}} for k in ['artifacts','experiments','tasks','threads','references','tabs']}},['title','description','synthetic','manuscript','artifacts','experiments','tasks','threads','references']),
  'Commit':obj({'id':S,'paper_id':UUID,'schema':{'enum':[1,2]},'sequence':{'type':'integer'},'branch':S,'branch_event':{'enum':['create','advance']},'parent':{'type':['string','null']},'parents':{'type':'array','items':S,'maxItems':3},'current_head':S,'current_branch':S,'branch_history':{'type':'array','items':S},'operation':S,'proposal':{'type':'object'},'merge':{'type':'object'},'fork':{'type':'object'},'git_commit':S,'actor':ref('Actor'),'created_at':{'type':'string','format':'date-time'},'note':S,'request_id':UUID,'request_hash':S,'state':ref('State')},['id','paper_id','sequence','parent','git_commit','actor','created_at','note','state']),
  'Export':obj({'schema':{'const':1},'paper_id':UUID,'records':{'type':'array','items':ref('Commit')},'artifacts':{'type':'object','additionalProperties':{'type':'string','contentEncoding':'base64'}}},['schema','paper_id','records','artifacts']),
 }},'paths':{}
}
SCHEMA['info']['version'] = '0.17.0'
SCHEMA['info']['description'] = 'Private Papertrail service. Sessions require CSRF headers; agents use scoped Bearer tokens. Working branches belong to the human creator or the human owner of their creating agent; that human and their active scoped agents may edit. Master content permits root and root-owned authorized agents. Only the human branch owner resolves competing submissions; only human root retains administration, deletion and explicit cross-branch merge completion. All authorized participants, including reviewers and agents, can comment on every branch including master and historical commits. Comments live in an independent database event log, retain commit references, and never advance content heads. Open ancestor comments remain visible until resolved. Only human root deletes discussions; all participants can reply, resolve and reopen. Discussion backup on papertrail/discussions is separate from content branches; no force push or automatic incoming merge. Imported attribution does not grant local privileges.'
SCHEMA['components']['schemas']['Branch'] = obj({'name':S,'head':S,'sequence':{'type':'integer'},'review':{'type':'boolean'},'creator':ref('Actor'),'can_edit':{'type':'boolean','description':'Whether this caller may change branch content, including membership and human-owner/root-agent restrictions.'}},['name','head','sequence','review','creator','can_edit'])
SCHEMA['components']['schemas']['Branch']['properties']['sync'] = obj({'state':{'enum':['local_only','pending','syncing','synchronized','failed']},'message':S,'checked_at':{'type':['string','null'],'format':'date-time'},'local_commit':S,'remote_commit':{'type':['string','null']}},['state','message','checked_at'])
SCHEMA['info']['description'] += ' Human root adds/removes papers through SSH repository registration. Saves enqueue outgoing pushes; a separate worker checks all configured branches every 60 seconds by default. Push failures retain accepted commits and appear in branch sync status. No automatic pull, merge, rebase or force push occurs. Imported working branches cannot inherit ownership through coincident local user IDs; fork them to edit.'
for name in ('Change', 'PaperEdit', 'ExperimentEdit'):
    SCHEMA['components']['schemas'][name]['properties']['expected_head'] = {'type':'string','description':'Pinned content base. Actual content advances require conflict review. Legacy discussion-only advances are accepted. For legacy comment commands this is the exact reviewed commit, which may be historical; no content head is advanced.'}
paths=SCHEMA['paths']
paths['/session/']={'get':{**operation('Get current identity and CSRF token; explicitly enabled local demo may prefill only Alice credentials'),'security':[]}}
paths['/login/']={'post':{**operation('Human login; obtain CSRF token from session first',obj({'username':S,'password':S},['username','password'])),'security':[]}}
paths['/logout/']={'post':operation('Sign out of the current human session',obj({}))}
paths['/account/']={'patch':operation('Update human profile or password; password change revokes owned agent tokens',obj({'current_password':S,'password':S,'name':S},['current_password']))}
preference_defaults = {'emailNotifications': False, 'emailComments': True, 'emailChatMentions': True, 'emailTasks': True, 'emailGeneralComments': False, 'darkMode': False, 'originalPaperColors': False, 'autoCompile': False, 'showPaperComments': True, 'showExperimentComments': False, 'showResolvedPaperComments': False, 'showResolvedExperimentComments': False, 'hideResolvedGeneralConversations': False, 'pdfZoom': 100}
preference_properties = {name: {'type': 'boolean', 'default': default} for name, default in preference_defaults.items()}
preference_properties['pdfZoom'] = {'type': 'integer', 'default': 100, 'minimum': 25, 'maximum': 300, 'description': 'Shared PDF zoom percentage for paper, editor, draft and comparison viewers.'}
SCHEMA['components']['schemas']['Preferences'] = {**obj(preference_properties, preference_defaults), 'additionalProperties': False}
preference_patch = {**obj({name: {key: value for key, value in prop.items() if key != 'default'} for name, prop in preference_properties.items()}), 'additionalProperties': False, 'minProperties': 1}
paths['/account/preferences/'] = {
    'get': operation('Read the signed-in human account preferences; defaults do not create stored values', result=ref('Preferences')),
    'patch': operation('Save only supplied preferences for the signed-in human. Independent of paper commits; no password required.', preference_patch, ref('Preferences')),
    'post': operation('Import legacy browser preferences into unset fields only; repeat-safe and never overwrites saved choices', preference_patch, ref('Preferences')),
}
for preference_operation in paths['/account/preferences/'].values():
    preference_operation['security'] = [{'sessionCookie': []}]
SCHEMA['components']['schemas']['RepositorySSHKey'] = obj({'id':UUID,'git_url':S,'public_key':S,'fingerprint':S,
    'created_at':{'type':'string','format':'date-time'},'last_test_at':{'type':['string','null'],'format':'date-time'},
    'last_test_ok':{'type':['boolean','null']},'last_test_message':S},['id','git_url','public_key','fingerprint','created_at','last_test_at','last_test_ok','last_test_message'])
paths['/account/ssh-keys/'] = {
    'get':operation('Root or a root agent granted repositories lists public repository key metadata. Private keys and paths are never returned.', result={'type':'array','items':ref('RepositorySSHKey')}),
    'post':operation('Root or a root agent granted repositories generates one dedicated server key per repository URL; repeated requests reuse the same key. Does not contact the Git host.',{**obj({'git_url':S},['git_url']),'additionalProperties':False},ref('RepositorySSHKey')),
}
paths['/account/ssh-keys/']['post']['responses']['201']=paths['/account/ssh-keys/']['post']['responses'].pop('200')
paths['/account/repository-connection/'] = {'post':operation('Root or a root agent granted repositories tests read access with ls-remote and strict host verification for managed keys. No remote writes. Successful read access does not prove write permission.',
    {**obj({'git_url':S,'ssh_key_id':{'type':['string','null'],'format':'uuid'}},['git_url']),'additionalProperties':False},
    obj({'ok':{'type':'boolean'},'message':S,'checked_at':{'type':'string','format':'date-time'}},['ok','message','checked_at']))}
for path in ('/account/ssh-keys/','/account/repository-connection/'):
    for method in paths[path].values(): method['security'] = [{'sessionCookie': []}]
agent_metadata = obj({'id':UUID,'name':S,'active':{'type':'boolean'},'expires_at':{'type':['string','null'],'format':'date-time','description':'Null means the token never expires. Revocation, disabled-owner and scope checks always apply.'},
    'revoked_at':{'type':['string','null'],'format':'date-time','description':'Original revocation time; null for active tokens and older records whose dates were not recorded.'},
    'paper_ids':{'type':'array','items':UUID}},['id','name','active','expires_at','revoked_at','paper_ids'])
paths['/agents/']={'get':operation('List owned active/unrevoked tokens, including expired tokens, plus at most three most recently revoked. Older records remain stored; undated legacy revocations sort last by stable ID. No credentials returned.',result={'type':'array','items':agent_metadata}),
    'post':operation('Each human can create agents for their own account within accessible papers; token returned once. Default 30-day expiry; never_expires=true selects no expiry. An agent granted agents may create a child bounded by its current permissions, scope and expiration; child delegation starts disabled.',
        {**obj({'name':S,'paper_ids':{'type':'array','items':UUID},'never_expires':{'type':'boolean','default':False}},['name','paper_ids']),'additionalProperties':False},
        obj({'id':UUID,'name':S,'token':S,'expires_at':agent_metadata['properties']['expires_at']},['id','name','token','expires_at']))}
paths['/users/']={'post':operation('Root or a root agent granted users creates ordinary users. Requires a valid unique username and initial password meeting password rules. No administrator privileges or paper memberships are granted. Other humans and agents without that delegated root authority are denied.',
    {**obj({'username':{'type':'string','maxLength':150},'name':{'type':'string','maxLength':80},'password':{'type':'string','minLength':12,'maxLength':1000,'writeOnly':True}},['username','password']),'additionalProperties':False},
    obj({'id':S,'username':S,'name':S},['id','username','name']))}
paths['/users/']['get']=operation('Root lists active human accounts for selecting paper collaborators. Root agents require the collaborators grant. Returns id, username and display name only, in username order; no passwords, email addresses or credentials.',result={'type':'array','items':obj({'id':S,'username':S,'name':S},['id','username','name'])})
paths['/users/{user_id}/remove/']={'parameters':[{'in':'path','name':'user_id','required':True,'schema':{'type':'integer','minimum':1}}], 'post':operation('Root or a root agent granted users removes an account by deactivation. confirmed must be true. Revokes owned agents and all memberships; cancels queued/running website requests and expires draft credentials. Retains account identity, private chat/draft history and all authored content. Root and the last active owner of a paper are protected. Repeat-safe; no content commits.',obj({'confirmed':{'const':True}},['confirmed']))}
paths['/users/']['post']['security']=[{'sessionCookie':[]}]
paths['/users/']['post']['responses']['201']=paths['/users/']['post']['responses'].pop('200')
paths['/agents/{agent_id}/revoke/']={'parameters':[{'in':'path','name':'agent_id','required':True,'schema':UUID}],'post':operation('Revoke an owned agent',obj({}))}
paths['/papers/']={'get':operation('List accessible papers with stable service-local number and download_name. Numbers survive renames, index rebuilds and remove/reimport; root also sees each paper Git URL'),'post':operation('Root or a root agent granted papers clones an SSH repository. Empty repositories start a paper; valid Papertrail repositories restore their complete archive. Other contents are rejected. Imported accounts and credentials are never trusted. Optional ssh_key_id must belong to this URL and is retained for background pushes; omission uses server SSH configuration.',obj({'id':UUID,'git_url':S,'title':S,'description':S,'ssh_key_id':UUID},['id','git_url']),ref('Commit'),True)}
paths['/papers/']['post']['responses']['201']=paths['/papers/']['post']['responses'].pop('200')
paths['/agents/']['post']['responses']['201']=paths['/agents/']['post']['responses'].pop('200')
paths['/papers/{paper_id}/']={'get':operation('Read current workspace or one historical commit',result=ref('Commit'))}
paths['/papers/{paper_id}/']['delete']={'summary':'Root or a root agent granted papers removes this paper from the website and stops synchronization. Upstream and retained local history remain intact.','responses':{'204':{'description':'Paper removed'},'403':{'description':'Root authority and delegated capability required'}}}
paths['/papers/{paper_id}/upstream/']={'get':operation('Root or a root agent granted repositories reads the paper repository URL and periodic synchronization interval')}
paths['/papers/{paper_id}/']['get']['parameters']=[{'in':'query','name':'commit','schema':S,'description':'Must be reachable from the selected branch. Omit for current head.'},{'in':'query','name':'branch','schema':{'type':'string','default':'master'}}]
paths['/papers/{paper_id}/changes/']={'post':operation('Publish one validated change against an expected head',ref('Change'),ref('Commit'),True)}
paths['/papers/{paper_id}/experiments/']={'post':operation('Commit a complete experiment edit and uploaded figures/scripts/inputs together. Existing scripts are retained, never executed. Figures: PNG/JPEG up to 16 million pixels or PDF. Large input references require SHA-256 checksums and are not fetched. All current branch permissions apply.',ref('ExperimentEdit'),ref('Commit'),True)}
paths['/papers/{paper_id}/history/']={'get':operation('Resumable activity feed: at most 100 commits, excluding state and request metadata')}
paths['/papers/{paper_id}/compare/']={'get':operation('Read Git/source/workspace differences between any two retained paper commits, regardless of branch or ancestry')}
paths['/papers/{paper_id}/compare/']['get']['parameters']=[{'in':'query','name':side,'required':True,'schema':{'type':'string','pattern':'^[a-f0-9]{64}$'},'description':'Full retained record ID; obtain from history. No Git revision expressions.'} for side in ('from','to')]
paths['/papers/{paper_id}/history/']['get']['parameters']=[{'in':'query','name':'after','schema':{'type':'integer','minimum':0}},{'in':'query','name':'branch','schema':S,'description':'Optional reachable-history filter; omit for the full graph and activity feed.'}]
paths['/papers/{paper_id}/branches/']={'get':operation('List branch heads, original creators and caller content permissions, including managed review branches',result={'type':'array','items':ref('Branch')}),'post':operation('Fork an official revision as its new creator without changing the source branch',obj({'name':S,'base_commit':S,'from_branch':{'type':'string','default':'master'},'expected_head':S,'note':S},['name','base_commit','expected_head','note']),ref('Commit'),True)}
paths['/papers/{paper_id}/merges/']={'get':operation('List merge reviews with derived open/stale/merged/cancelled status'),'post':operation('Create a review branch pinned to source and target heads',obj({'source_branch':S,'target_branch':{'type':'string','default':'master'},'source_head':S,'target_head':S,'note':S},['source_branch','source_head','target_head','note']),ref('Commit'),True)}
paths['/papers/{paper_id}/merges/{proposal_id}/']={'get':operation('Inspect merged draft, conflicts, decisions, discussion and stale status'),'post':operation('Save a review action; legacy completion requires destination ownership, delegated merges/content/publish for agents, final compilation and current pinned heads; master requires root authority',obj({'action':{'enum':['resolve','comment','refresh','cancel','complete']},'expected_review':S,'note':S,'payload':obj({'conflict_id':S,'choice':{'enum':['target','source','custom']},'value':S,'reason':S,'body':S}),'expected_source':S,'expected_target':S,'confirm_review':{'type':'boolean'}},['action','expected_review','note']),ref('Commit'),True)}
for name in ('branches','merges'):
    post=paths[f'/papers/{{paper_id}}/{name}/']['post'];post['responses']['201']=post['responses'].pop('200')
paths['/papers/{paper_id}/members/']={'get':operation('Paper owner lists paper memberships'),'post':operation('Root grants an existing account editor/reviewer membership; non-root paper owners and their agents cannot manage collaborators. Existing paper access and delegated collaborator permissions still apply.',obj({'username':S,'role':{'enum':['editor','reviewer']}},['username','role']))}
paths['/papers/{paper_id}/members/remove/']={'post':operation('Root removes one existing user from this paper with explicit confirmation. Root agents require collaborators permission. Root paper access is protected. Other memberships and the account stay active; the user and their agents lose this paper access, pending website requests are cancelled and draft credentials expire. Authorship/content preserved; response is the updated membership list. An absent membership is a successful no-op.', obj({'username':S,'confirmed':{'const':True}},['username','confirmed']))}
paths['/papers/{paper_id}/participants/']={'get':operation('List General, active paper users and their active unexpired paper-scoped agents for addressing comments. Available to all paper participants; no credentials returned.',result={'type':'array','items':ref('Recipient')})}
paths['/papers/{paper_id}/export/']={'get':operation('Export retained history and referenced artifacts; excludes private security state',result=ref('Export'))}
upload=operation('Upload a versioned PDF up to 12 MB',result=ref('Commit'),write=True)
upload['requestBody']={'required':True,'content':{'multipart/form-data':{'schema':obj({'file':{'type':'string','format':'binary'},'branch':{'type':'string','default':'master'},'expected_head':S,'note':S},['file','expected_head','note'])}}}
paths['/papers/{paper_id}/manuscript/']={'post':upload}
paths['/papers/{paper_id}/edit/']={'post':operation('Commit edited text, generated PDF and required comment atomically; root and root-owned authorized agents may target master',ref('PaperEdit'),ref('Commit'),True)}
preview=operation('Render a private draft without publishing artifacts or history',obj({'branch':S,'expected_head':S,'document':ref('ManuscriptSource'),'include_source_map':{'type':'boolean','default':False,'description':'Return JSON with a base64 PDF and source-line/page associations instead of raw PDF bytes.'}},['branch','expected_head','document']))
preview['responses']['200']={'description':'Temporary draft; no publication. JSON only when include_source_map is true; otherwise PDF bytes.','content':{'application/pdf':{'schema':{'type':'string','format':'binary'}},'application/json':{'schema':obj({'pdf_base64':{'type':'string','contentEncoding':'base64'},'pdf_sha256':{'type':'string','pattern':'^[a-f0-9]{64}$'},'source_map':{'type':'array','description':'Optional page map: one-based body source lines and PDF pages. Empty for Markdown or unavailable maps.','items':obj({'line':{'type':'integer','minimum':1},'page':{'type':'integer','minimum':1}},['line','page'])}},['pdf_base64','pdf_sha256','source_map'])}}}
paths['/papers/{paper_id}/edit/']['post']['responses']['400']['description']='Invalid draft or failed compilation; no commit, branch or artifact is added. A successful earlier preview never authorizes changed source.'
paths['/papers/{paper_id}/edit/preview/']={'post':preview}
paths['/papers/{paper_id}/artifacts/{digest}/']={'get':{'summary':'Read a published artifact under current paper permissions','parameters':[{'in':'path','name':'digest','required':True,'schema':{'type':'string','pattern':'^[a-f0-9]{64}$'}}],'responses':{'200':{'description':'Verified manuscript bytes','content':{'application/pdf':{'schema':{'type':'string','format':'binary'}}}}}}}
paths['/papers/{paper_id}/artifacts/{digest}/']['get']['parameters'].extend([{'in':'query','name':'name','schema':file_reference['properties']['name'],'description':'Optional download filename. Manuscripts require paper_<number>[_<ASCII-title>].pdf with the matching paper number and at most 64 title characters; experiment filenames retain their existing validation.'},{'in':'query','name':'download','schema':{'enum':['1']},'description':'Download rather than display a manuscript or figure. Other reproduction files always download.'}])
paths['/papers/{paper_id}/artifacts/{digest}/']['get']['responses']['200']={'description':'Checksum-verified retained manuscript or experiment file, including historical figures.','content':{kind:{'schema':{'type':'string','format':'binary'}} for kind in ['application/pdf','image/png','image/jpeg','application/octet-stream']}}
paths['/schema/']={'get':operation('This OpenAPI specification')}
for path,methods in paths.items():
    if '{paper_id}' in path:methods['parameters']=[{'in':'path','name':'paper_id','required':True,'schema':UUID}]
    if '{proposal_id}' in path:methods['parameters'].append({'in':'path','name':'proposal_id','required':True,'schema':UUID})

# Database discussions supersede discussion-in-content snapshots from earlier versions.
SCHEMA['components']['schemas']['DiscussionState'] = obj({'paper_id':UUID,'branch':S,'commit_id':S,'revision':{'type':'integer'},'threads':{'type':'object','additionalProperties':{'type':'object'}},'backup':{'type':'object'}},['paper_id','branch','commit_id','revision','threads','backup'])
SCHEMA['components']['schemas']['DiscussionWrite'] = obj({'event':{'type':'object'},'discussion':ref('DiscussionState')},['event','discussion'])
SCHEMA['components']['schemas']['Export']['properties']['discussions'] = obj({'schema':{'const':1},'paper_id':UUID,'events':{'type':'array','items':{'type':'object'}}},['schema','paper_id','events'])
paths['/papers/{paper_id}/discussions/'] = {
 'parameters':[{'in':'path','name':'paper_id','required':True,'schema':UUID}],
 'get':operation('Read live database discussions attached to the selected commit or its ancestors. Query branch and optional commit. Resolved/deleted entries remain available for filtering and audit.',result=ref('DiscussionState')),
 'post':operation('Any paper participant may comment/reply/resolve on any branch including master; only root or a root agent granted deletions deletes. Supply commit_id of the version reviewed. Does not advance content heads. Resolve/delete may include expected_version to detect concurrent thread changes.',obj({'branch':S,'commit_id':S,'command':{'type':'object'}},['branch','commit_id','command']),ref('DiscussionWrite'),True),
}
paths['/papers/{paper_id}/discussions/']['get']['parameters'] = [
 {'in':'query','name':'branch','schema':{'type':'string','default':'master'}},
 {'in':'query','name':'commit','schema':S},
]
paths['/papers/{paper_id}/changes/']['post']['summary'] += ' Legacy comment/resolve/delete-comment commands write to the discussion database and return DiscussionWrite; expected_head identifies the reviewed commit.'
paths['/papers/{paper_id}/changes/']['post']['responses']['200'] = response({'oneOf':[ref('Commit'),ref('DiscussionWrite')]})
paths['/papers/{paper_id}/merges/{proposal_id}/']['post']['summary'] += ' Comment actions use the discussion database and leave review/content heads unchanged.'
paths['/papers/{paper_id}/merges/{proposal_id}/']['post']['responses']['200'] = response({'oneOf':[ref('Commit'),ref('DiscussionWrite')]})


# Same-branch competing content submissions, separate from explicit branch merges.
SCHEMA['components']['schemas']['ContentConflict'] = obj({
 'id':UUID,'paper_id':UUID,'review_url':S,'paper_title':S,'created_at':S,'updated_at':S,
 'branch':S,'base_commit':S,'target_commit':S,'revision':{'type':'integer'},
 'status':{'enum':['pending','resolved','discarded']},'stale':{'type':'boolean'},
 'can_resolve':{'type':'boolean'},'incoming_actor':ref('Actor'),'current_actor':ref('Actor'),
 'note':S,'result_commit':S,'remaining':{'type':'integer'},'state':{'type':'object'},
 'conflicts':{'type':'array','items':obj({'id':S,'path':{'type':'array','items':S},'kind':S,
    'base':{},'current':{},'incoming':{},'missing':{'type':'object'},'allow_custom':{'type':'boolean'},
    'resolution':{'type':['object','null']}},['id','path','kind','base','current','incoming','missing','allow_custom','resolution'])},
 'incoming_files':{'type':'array','items':ref('EvidenceFile')},'audit':{'type':'array','items':{'type':'object'}}},
 ['id','paper_id','review_url','branch','base_commit','target_commit','revision','status','stale','can_resolve'])
review_action=obj({'action':{'enum':['resolve','refresh','discard','complete']},'expected_revision':{'type':'integer'},
 'conflict_id':S,'choice':{'enum':['current','incoming','custom']},'value':S,'confirmed':{'type':'boolean'},'note':S},
 ['action','expected_revision'])
review_path='/papers/{paper_id}/conflicts/'
paths[review_path]={'get':operation('List pending competing submissions; optional branch filter. Any paper participant can read. Summaries omit state/conflicts/files/audit.',result={'type':'array','items':ref('ContentConflict')})}
paths[review_path]['get']['parameters']=[{'in':'query','name':'branch','schema':S}]
paths[review_path+'{review_id}/']={
 'get':operation('Read saved base/current/incoming conflicts and decisions',result=ref('ContentConflict')),
 'post':operation('Human owner saves each conflict choice, refreshes a stale comparison, discards, or confirms completion. Complete requires all choices, confirmed=true, a commit note, current pinned head and successful final compilation. Refresh clears decisions. Request IDs support exact retries.',review_action,ref('ContentConflict'),True)}
paths[review_path+'{review_id}/preview/']={'post':operation('Compile the selected result without advancing content. Requires matching revision and current target; all conflicts resolved.',obj({'expected_revision':{'type':'integer'}},['expected_revision']),obj({'pdf_base64':{'type':'string','contentEncoding':'base64'},'revision':{'type':'integer'}},['pdf_base64','revision']))}
paths[review_path+'{review_id}/artifacts/{digest}/']={'get':{'summary':'Download a retained incoming file under current paper access; scripts/inputs download and never execute. download=1 requests an attachment; manuscript name may use paper_<number>[_<ASCII-title>].pdf.','responses':{'200':{'description':'Verified file bytes'}}}}
for path,methods in list(paths.items()):
    if path.startswith('/papers/') and '/conflicts/' in path:
        methods['parameters']=[{'in':'path','name':'paper_id','required':True,'schema':UUID}]
        if '{review_id}' in path: methods['parameters'].append({'in':'path','name':'review_id','required':True,'schema':UUID})
        if '{digest}' in path: methods['parameters'].append({'in':'path','name':'digest','required':True,'schema':S})
for route in ('changes','edit','experiments','manuscript'):
    paths[f'/papers/{{paper_id}}/{route}/']['post']['responses']['409']={
     'description':'On a valid competing content save, incoming state/files are retained and conflict_review identifies a durable review. review_url is a same-origin human website link, requiring login and paper access. No content head advance. Other stale/invalid-retry errors may omit conflict_review and review_url.',
     'content':{'application/json':{'schema':obj({'detail':S,'conflict_review':UUID,'review_url':S},['detail'])}}}
paths['/conflicts/']={'get':operation('Owner inbox across all accessible papers/branches. Agents require conflicts permission. Only pending reviews the caller can resolve; removed papers, revoked memberships and imported unowned branches excluded. Summaries include paper_title and review_url; no state/conflicts/files/audit. Normal paper scopes and owner rights still apply.',
    result=obj({'count':{'type':'integer'},'items':{'type':'array','items':ref('ContentConflict')}},['count','items']))}


SCHEMA['components']['schemas']['Section'] = obj({'id':UUID,'title':S,'description':S,'position':{'type':'integer','minimum':0},'actor':ref('Actor'),
 'removed':{'type':'boolean','description':'Hidden from active navigation; identity, experiment associations and discussions are retained.'},
 'paper_link':{'oneOf':[{'type':'null'},obj({'page':{'type':'integer','minimum':1,'maximum':10000},'manuscript_sha256':S,'commit_id':S},['page','manuscript_sha256','commit_id'])]}},['id','title','position'])
SCHEMA['components']['schemas']['State']['properties']['tabs'] = {'type':'object','additionalProperties':ref('Section')}
paths['/papers/{paper_id}/changes/']['post']['summary'] += ' Section commands: tab creates/edits manual titles and optional paper page links; tab_order lists every active section; tab_remove removes navigation without deleting experiments/comments; tab_experiments replaces membership in that section without duplicating experiments. Section updates obey ordinary branch ownership and preserve full commit snapshots. Up to 40 active and 400 retained sections.'

# 0.18: every connector uses the same API and current delegation checks.
SCHEMA['info']['version'] = '0.19.0'
SCHEMA['info']['description'] = '''Private Papertrail service. Humans use sessions with CSRF; agents use scoped revocable Bearer tokens. Working branches belong to their human creator and authorized agents; master belongs to root and authorized root agents. Per-agent Disabled/Requires approval/Allowed capabilities are stored in the database and bounded by the owner's current privileges. Staging retains unpublished paper, experiment, section and file changes and shared branch-merge reviews. Merge reviews pin both heads and their common ancestor, permit saved conflict choices through the conflicts grant, and publish one two-parent merge with the separate merges grant and destination ownership. Root reviews experiment deletion/restoration choices. Review tasks use restricted task credentials. Only the human owner approves mandatory review. Publication checks exact proposal revision, branch head, evidence and compilation, then creates one content commit and schedules upstream synchronization. Discussion and staging comments are independent database events. Uploaded scripts are retained, never executed. Compute runs are reported from external tools. Administrative approval binds an exact request, expires, and cannot be self-approved. No force push or automatic incoming merge. Imported attribution grants no local rights.'''
from .agent_permissions import CAPABILITIES, LEVELS
permissions_schema = {'type':'object','additionalProperties':False,'properties':{k:{'enum':list(LEVELS),'description':v[0],'default':v[1]} for k,v in CAPABILITIES.items()}}
paths['/capabilities/']={'get':operation('Discover authenticated actor, effective delegated capabilities and privilege ceiling')}
paths['/agents/{agent_id}/permissions/']={'get':operation('Human owner reads per-agent grants'),'patch':operation('Human owner saves per-agent grants; agents cannot grant themselves authority',obj({'permissions':permissions_schema},['permissions']))}
paths['/staging/']={'get':operation('Accessible paper proposals; mine=1 filters owner or proposer; closed=1 includes published/closed')}
paths['/papers/{paper_id}/staging/']={
 'get':operation('List proposals on a paper, optionally filtered by branch'),
 'post':operation('Create unpublished workspace at exact branch head; review mode cannot be relaxed. For a branch merge provide merge_source_branch and expected_source; branch is the destination, whose owner must publish',obj({'title':S,'branch':S,'expected_head':S,'review_first':{'type':'boolean','default':True},'merge_source_branch':S,'expected_source':S},['title','branch','expected_head']),write=True),
}
for list_path in ('/staging/', '/papers/{paper_id}/staging/'):
    paths[list_path]['get']['parameters'] = [{'in': 'query', 'name': 'kind', 'required': False,
        'schema': {'type': 'string', 'enum': ['content', 'merge']},
        'description': 'Filter saved content drafts or branch merge reviews before the list limit. Omit for both.'}]
staged_commands = [*commands, command('paper',{'document':ref('ManuscriptSource'),'description':S},['document']), command('manuscript',{'pdf_base64':S,'name':S},['pdf_base64'])]
# Only content commands are accepted; discussion mutations use independent endpoints.
staged_commands = [c for c in staged_commands if c['properties']['type']['const'] not in ('comment','resolve')]
import copy as _copy
staged_commands = _copy.deepcopy(staged_commands)
next(c for c in staged_commands if c['properties']['type']['const']=='experiment')['properties']['uploads']=SCHEMA['components']['schemas']['ExperimentEdit']['properties']['uploads']
SCHEMA['components']['schemas']['StagingCommand']={'oneOf':staged_commands}
staging_action=obj({'action':{'enum':['save','run','refresh','resolve','submit','request_changes','reject','publish']},'expected_revision':{'type':'integer','minimum':1},'commands':{'type':'array','minItems':1,'maxItems':100,'items':ref('StagingCommand')},'title':S,'run':obj({'id':UUID,'status':{'enum':['planned','running','completed','failed','cancelled']},**{k:S for k in ['title','command','environment','parameters','job_id','location','summary']}},['id','status']),'conflict_id':S,'choice':{'enum':['current','incoming','custom']},'value':S,'note':S,'expected_head':S,'expected_source':S,'confirmed':{'type':'boolean'}},['action','expected_revision'])
paths['/papers/{paper_id}/staging/{proposal_id}/']={'get':operation('Read draft, rendered evidence, diff, revision comments and conflicts; revision=N reads a retained historical snapshot'), 'post':operation('Save or review a pinned proposal revision; publish requires current head, note and explicit confirmation. Merge proposals accept resolve/refresh/review actions, not save/run; publication also requires exact expected_source and destination ownership. Conflicts permission is separate from merges publication permission. Required human review cannot be bypassed',staging_action,write=True)}
paths['/papers/{paper_id}/staging/{proposal_id}/']['get']['summary'] += ' changes summarizes paper edits and added/updated/removed/restored experiments and tabs relative to the pinned destination; state remains the full proposed workspace. Normalized diffs omit compiled PDF metadata and historical discussions.'
paths['/papers/{paper_id}/staging/{proposal_id}/comments/']={'post':operation('All paper participants can discuss a retained draft revision; no branch commit',obj({'revision':{'type':'integer'},'body':S},['revision','body']),write=True)}
staging_action['properties']['action']['enum'].append('edit_paper')
staging_action['properties']['document'] = ref('ManuscriptSource')
paths['/papers/{paper_id}/staging/{proposal_id}/']['post']['summary'] += ' edit_paper saves document corrections to the resolved combined manuscript; requires conflicts permission and fresh heads, retains revision history, invalidates readiness, and preserves corrections through refresh with explicit conflicts against updated branch content.'
paths['/papers/{paper_id}/staging/{proposal_id}/preview/']={'post':operation('Compile combined proposal and return pdf_base64, without publication',obj({'expected_revision':{'type':'integer'}},['expected_revision']))}
paths['/papers/{paper_id}/staging/{proposal_id}/credential/']={'post':operation('Authorized agent obtains a seven-day maximum credential restricted to this open review task; plaintext returned once',obj({}))}
paths['/papers/{paper_id}/staging/{proposal_id}/artifacts/{digest}/']={'get':operation('Read file retained in this proposal; revision=N pins historical file membership; download=1 requests an attachment; manuscript name may use paper_<number>[_<ASCII-title>].pdf')}
paths['/approvals/']={'get':operation('Human owner lists administrative/comment action requests; agents see only their own')}
paths['/approvals/{approval_id}/']={'get':operation('Read exact redacted request and action status'),'post':operation('Human owner approves or rejects an exact unexpired request',obj({'action':{'enum':['approve','reject']}},['action']))}
for path, methods in paths.items():
 for method, op in methods.items():
  if method in ('post','patch','delete'):
   op.setdefault('parameters',[]).append({'in':'header','name':'X-Papertrail-Approval','required':False,'schema':UUID,'description':'For a delegated action requiring approval, retry its exact original request and Idempotency-Key with this ID after the human approves. Content publication requiring review uses staging instead.'})
for op in paths['/account/preferences/'].values():
 op.pop('security',None)
paths['/papers/{paper_id}/manuscript/']['post'].setdefault('requestBody',{}).setdefault('content',{})['application/json']={'schema':obj({'branch':S,'expected_head':S,'note':S,'name':S,'pdf_base64':S},['expected_head','note','pdf_base64'])}

# Paper-wide collaboration is separate from content branch history.
SCHEMA['info']['version'] = '0.20.0'
SCHEMA['info']['description'] += ' Personal Pending and paper Chat rooms are scoped to one paper. Only root (or explicitly authorized root agents) manages collaborators; all members can manage their own agents. Reminders, rooms and messages are database records, not content commits. Root may inspect another paper participant’s Pending list without gaining their reminder or approval authority.'
paths['/papers/{paper_id}/pending/']={'get':operation('Read own Pending across all branches, including owned-agent recipients, ready draft approvals, open merge reviews, paper-scoped agent approvals and personal reminders. user_id selects another paper participant only for root with users permission; kind=comment|general_comment|tagged_comment|draft|merge|reminder|approval; kind=general_comment selects unresolved conversations containing a General recipient, visible to every paper participant until resolved and restored when reopened. kind=comment includes both personal and General comments; counts.general_comment and counts.tagged_comment are subsets of counts.comment, counted once in pending_count. kind=tagged_comment selects explicit requests to the selected user or their owned agents. tagged, tagged_user, tagged_agents and tagged_comment_ids retain targeting even after General replies; comment_id identifies the displayed addressed comment. include_done=1; offset pagination returns 50 items, counts and next_offset.')}
reminder_create=obj({'title':{'type':'string','maxLength':240},'notes':{'type':'string','maxLength':10000}},['title'])
reminder_update=obj({**reminder_create['properties'],'status':{'enum':['open','in_progress','done']},'expected_revision':{'type':'integer','minimum':1}},['expected_revision'])
paths['/papers/{paper_id}/reminders/']={'post':operation('Create a personal database reminder for the authenticated human or agent owner. Requires reminders permission; cannot assign another owner.',reminder_create,write=True)}
paths['/papers/{paper_id}/reminders/{reminder_id}/']={'post':operation('Update own reminder with exact expected_revision; root views others read-only.',reminder_update,write=True)}
paths['/papers/{paper_id}/rooms/']={'get':operation('List shared rooms in this paper, 50 per page; follow next_cursor using before. attention_count per room and in the response counts unresolved conversations explicitly addressed to the authenticated user or their owned agents (General is excluded). attention_only=1 filters before pagination.'),'post':operation('Any participant with comments permission creates a paper room.',obj({'title':{'type':'string','maxLength':120}},['title']),write=True)}
room_message=obj({'body':{'type':'string','maxLength':10000},'recipient':recipient_choice},['body'])
paths['/papers/{paper_id}/rooms/{room_id}/threads/']={'get':operation('List room conversations, 50 per page; before=next_cursor. hide_resolved=1 excludes resolved conversations; tagged=1 returns unresolved conversations addressed to the caller or owned agents. Filters apply before pagination. Human responses include private expanded state, defaulting to open expanded/resolved collapsed; regular agent reads do not reveal the owner’s private display choices. tagged, tagged_user, tagged_agents and tagged_comment_ids identify addressed comments. All paper participants can read.'),'post':operation('Start a conversation. General by default; all paper participants see General conversations in Pending until resolved. Explicit user/agent recipients reach that user or agent owner.',room_message,write=True)}
paths['/papers/{paper_id}/rooms/{room_id}/threads/{thread_id}/']={'get':operation('Read a conversation and retained author/recipient identities.'),'post':operation('Append a reply without overwriting others, or resolve/reopen with exact expected_revision. All room writes require comments permission and stable idempotency UUID; no branch changes.',obj({'action':{'enum':['reply','resolve']},**room_message['properties'],'resolved':{'type':'boolean'},'expected_revision':{'type':'integer','minimum':1}},['action']),write=True)}
paths['/papers/{paper_id}/rooms/{room_id}/threads/{thread_id}/view/']={'patch':operation('Save only the authenticated account’s expanded boolean for this conversation. Human session or explicit account permission required; membership and room/thread scope enforced. Repeat-safe atomic upsert; no discussion revision, event or content commit. Other participants’ choices cannot be read or changed.', {**obj({'expanded':{'type':'boolean'}},['expanded']),'additionalProperties':False}, obj({'expanded':{'type':'boolean'}},['expanded']))}
for path, methods in paths.items():
    if '/rooms/' in path or '/reminders/' in path or path.endswith('/pending/'):
        import re as _re
        methods['parameters']=[{'in':'path','name':name,'required':True,'schema':UUID} for name in _re.findall(r'{(.*?)}',path)]

# Optional locations extend database discussions without changing their original commit.
SCHEMA['info']['version']='0.21.0'
anchor_rect=obj({key:{'type':'number','minimum':0,'maximum':1} for key in ('x','y','width','height')},['x','y','width','height'])
anchor_input={**obj({'kind':{'enum':['text','area']},'page':{'type':'integer','minimum':1,'maximum':10000},
    'rects':{'type':'array','minItems':1,'maxItems':100,'items':anchor_rect},
    'quote':{'type':'string','maxLength':10000},'prefix':{'type':'string','maxLength':200},'suffix':{'type':'string','maxLength':200}},['kind','page','rects']),
    'additionalProperties':False,'description':'One PDF page, normalized top-left coordinates. Area uses one rectangle and no text fields. Text requires quote and may include surrounding context. Source commit and PDF identity are assigned by the server; read the exact PDF before selecting positions.'}
SCHEMA['components']['schemas']['CommentAnchorInput']=anchor_input
SCHEMA['components']['schemas']['CommentAnchor']=obj({**anchor_input['properties'],'commit_id':S,'paper_version':S},['kind','page','rects','quote','prefix','suffix','commit_id','paper_version'])
commands[1]['properties']['anchor']=ref('CommentAnchorInput')
paths['/papers/{paper_id}/discussions/']['post']['summary'] += ' New paper comments may include command.anchor. Replies cannot replace anchors. type=reanchor requires id, expected_version and anchor; preserves original location, appends authenticated location history, and does not resolve the discussion. Coordinate/quote validity is checked; actual PDF page/text discovery belongs to the client.'
paths['/papers/{paper_id}/discussions/']['get']['summary'] += ' Anchored threads include immutable anchor, anchor_updates and display_anchor selected from the requested revision ancestry. A changed PDF does not imply that its old coordinates remain valid. Website-only inferred unique text relocation is not a database reattachment; uncertain or area locations require review.'
SCHEMA['info']['description'] += ' Passage/area comments retain original PDF identity and scale-independent coordinates. Reattachment is audited with optimistic thread version checks and never advances content heads. Existing discussion exports include these locations. Website relocation uses unique normalized quote plus context matches; it never resolves a comment automatically.'

# Shared General recipients are included in every authorized participant's Pending.
SCHEMA['info']['version']='0.21.1'

# Private chat uses separate owner-only database records and outbound workers.
SCHEMA['info']['version']='0.22.11'
SCHEMA['info']['description'] = SCHEMA['info']['description'].replace('No general execution or chatbot endpoints.',
    'Private chat delegates requests to an owner-run Codex or Claude worker; the website does not call a model provider or run uploaded scripts.')
SCHEMA['info']['description'] += (' Private chats, editor buffers, native session IDs and local approval decisions stay in the database, outside Git exports. '
    'Only the owner and the selected account agent can read a conversation; root has no override. '
    'Each claimed request has a 90-second renewable lease and a short-lived paper/draft/proposal-scoped token. '
    'Agent content publication requires human review by default; the owner may explicitly allow commits in per-agent preferences. '
    'Draft-only requests cannot publish even with that grant; review-first requests cannot approve themselves. Native command approvals never grant paper publication rights.')
draft_payload = {'type':'object','description':'Paper: document {format,title,body}, description and optional compile_error. '
    'Experiment: fields {title,question,summary,conclusions,metrics,note,tab_ids}; metrics remains raw text; '
    'evidence {subsections:[{id,title,explanation,charts,tables}],reproductions:{id:recipe}}; scripts [{name,content}]; '
    'uploads {sha256:{sha256,content_base64}}. Same evidence shapes as committed experiments, with empty/unfinished '
    'values allowed. Every update replaces the entire buffer: preserve unchanged fields and uploads. Maximum 16 MiB.'}
SCHEMA['components']['schemas']['EditorBuffer']=draft_payload
context = obj({'branch':S,'base_commit':S,'draft_id':UUID,'draft_revision':{'type':'integer','minimum':1},'proposal_id':UUID,
    'attachments':{'type':'array','maxItems':3,'items':obj({'name':{'type':'string','maxLength':240},'text':{'type':'string','maxLength':256000}},['name','text'])}})
chat_paths={
 '/chat/context/':{'get':operation('Current request context for a scoped runtime token, including attachments, captured draft, policy and proposal; job is null for ordinary credentials.')},
 '/chat/services/':{'get':operation('List only your services; readiness includes native login check and last contact.'),
    'post':operation('Account-level agent registers its worker. Live instance takeover and provider changes are refused.',obj({
        'id':UUID,'instance':UUID,'provider':{'enum':['codex','claude']},'label':S,'machine':S,'working_directory':S,'runtime_ready':{'type':'boolean'},'error':S},
        ['id','instance','provider','label','machine','working_directory']))},
 '/chat/services/{service_id}/':{'post':operation('Worker heartbeat renews active leases. action=stop, sent after native process shutdown, releases the service immediately, revokes unfinished requests and preserves them as interrupted. runtime_ready=false alone means connected but not ready.',obj({'instance':UUID,'action':{'enum':['heartbeat','stop'],'default':'heartbeat'},'runtime_ready':{'type':'boolean'},'error':S},['instance'])),
    'patch':operation('Owner pauses/resumes new requests; current work continues.',obj({'paused':{'type':'boolean'}},['paused']))},
 '/chat/services/{service_id}/claim/':{'post':operation('Account-level worker atomically claims one queued job. A nonempty result includes a scoped token, claim and session ID; do not log the token.',obj({'instance':UUID},['instance']))},
 '/chat/jobs/{job_id}/':{'post':operation('Account-level worker callback; exact instance and claim required. complete/fail event_id is stable across delivery retries. release acknowledges a stopped cancelled process.',obj({
    'instance':UUID,'claim':UUID,'action':{'enum':['status','release','session','progress','approval','complete','fail']},'event_id':UUID,
    'session_id':S,'detail':S,'body':S,'runtime_id':S,'kind':{'enum':['permission','input']},'payload':{'type':'object'}},['instance','claim','action']))},
 '/papers/{paper_id}/chat/':{'get':operation('Owner-only conversations and services for this paper; archived=1 includes archived chats.'),
    'post':operation('Create a conversation and queue native initialization; same Idempotency-Key returns the same chat.',obj({'service_id':UUID,'branch':S,'title':S,'session_id':S},['service_id']),write=True)},
 '/papers/{paper_id}/chat/{chat_id}/':{'get':operation('Private conversation, recent jobs, service presence and pending local permissions/questions.'),
    'patch':operation('Human owner renames, archives, pauses or saves chat display state.',obj({'title':S,'archived':{'type':'boolean'},'paused':{'type':'boolean'},
        'client_state':obj({'composer':S,'read_id':{'type':'integer'},'scroll':{'type':'number'},'selected_at':{'type':'number'},'review_first':{'type':'boolean'},'recent_drafts_collapsed':{'type':'boolean'}})}))},
 '/papers/{paper_id}/chat/{chat_id}/messages/':{'get':operation('Recent 50 user-visible messages; before/after integer cursors page retained history; response items and has_more. Answered questions include paired question/answer text and metadata.input_exchange. Older generic answer messages are enriched from retained private decisions without changing IDs or stored history.'),
    'post':operation('Human owner queues a request and saves its exact branch/editor context. Save and supply draft_revision before sending. Draft requests force review and cannot publish.',obj({'body':{'type':'string','maxLength':32000},'context':context,'review_first':{'type':'boolean','default':True}},['body']),write=True)},
 '/papers/{paper_id}/chat/{chat_id}/jobs/{job_id}/':{'post':operation('Human owner cancels or explicitly resumes failed/interrupted work after inspecting saved results. Never automatically repeat an uncertain local command.',obj({'action':{'enum':['cancel','retry']},'confirmed':{'type':'boolean'}},['action']))},
 '/papers/{paper_id}/chat/{chat_id}/approvals/{approval_id}/':{'post':operation('Human owner answers an exact live approval. Local permissions allow once/deny/cancel; input requests answer with question-ID keys and retain the full exchange in chat history. Identical retries do not duplicate messages. Expired decisions cannot authorize work.',obj({'decision':{'enum':['allow','deny','cancel','answer']},'answer':{'type':'object','additionalProperties':S}},['decision']))},
 '/papers/{paper_id}/drafts/':{'get':operation('Human owner finds recoverable open editor drafts; optional kind, branch, base_commit, target filters.'),
    'post':operation('Human owner creates an unfinished paper or experiment buffer; no compilation or Git commit.',obj({'kind':{'enum':['paper','experiment']},'branch':S,'base_commit':S,'target':S,'payload':ref('EditorBuffer')},['kind','branch','base_commit','payload']),write=True)},
 '/papers/{paper_id}/drafts/{draft_id}/':{'get':operation('Read owner editor buffer and revision; history=1 includes last ten snapshots. Agent needs the matching request token.'),
    'patch':operation('Replace buffer only at expected_revision. Conflicts return 409 without overwrite. Only the human owner can close the buffer.',obj({'expected_revision':{'type':'integer','minimum':1},'payload':ref('EditorBuffer'),'closed':{'type':'boolean'}},['expected_revision']),write=True)},
}
for path, methods in chat_paths.items():
    import re as _re
    if '{' in path:
        methods['parameters']=[{'in':'path','name':name,'required':True,'schema':UUID} for name in _re.findall(r'{(.*?)}',path)]
    paths[path]=methods
for path in ('/chat/services/','/papers/{paper_id}/chat/','/papers/{paper_id}/chat/{chat_id}/messages/','/papers/{paper_id}/drafts/'):
    paths[path]['post']['responses']['201']=paths[path]['post']['responses'].pop('200')

# Saved draft deletion retains history and never deletes content commits.
paths['/papers/{paper_id}/staging/{proposal_id}/']['delete'] = operation(
    'Human owner deletes an unpublished content draft at its exact revision. Requires confirmed=true; active agent requests must finish or stop first. Retains history, revokes review credentials and removes the draft from normal reads/lists/chat links. Published drafts and merges cannot be deleted.',
    obj({'expected_revision': {'type': 'integer', 'minimum': 1}, 'confirmed': {'type': 'boolean'}}, ['expected_revision', 'confirmed']), write=True)
paths['/papers/{paper_id}/chat/{chat_id}/']['get']['summary'] += ' Includes recent_drafts: up to three distinct non-deleted proposals ordered by their newest request in this conversation, with title, branch, status and last_requested_at.'

# Remote MCP discovers the same contract, including intentionally human-only routes.
SCHEMA['info']['version'] = '0.24.0'
paths['/schema/']['get']['parameters'] = [
    {'in':'query','name':'catalog','schema':{'enum':['1']},'description':'List every operation concisely.'},
    {'in':'query','name':'search','schema':S,'description':'Filter catalog by path or summary.'},
    {'in':'query','name':'path','schema':S,'description':'Exact catalog path template; returns one operation and referenced definitions.'},
    {'in':'query','name':'method','schema':{'enum':['GET','POST','PATCH','DELETE']}},
    {'in':'query','name':'topic','schema':S,'description':'Empty lists workflow guides; context gives the complete context/monitoring checklist; all returns every guide; otherwise returns the named guide.'},
    {'in':'query','name':'mcp','schema':{'enum':['1']},'description':'Connection metadata for this website origin; never contains credentials.'},
]
SCHEMA['x-mcp'] = {'path':'/mcp','transport':'streamable-http','authentication':'Bearer agent token',
                   'stateless':True,'discovery':'/api/schema/?mcp=1','guides':'/api/schema/?topic='}

# Public room directory; private, explicitly joined Chat streams (separate from Agent chat).
_room_base='/papers/{paper_id}/rooms/'
_room=_room_base+'{room_id}/'
_chat_description={'type':'string','minLength':1,'maxLength':3000}
_chat_title={'type':'string','minLength':1,'maxLength':120}
_chat_revision={'type':'integer','minimum':1}
_chat_bool={'type':'boolean'}
_chat_attachment=obj({'id':UUID,'name':S,'media_type':S,'size':{'type':'integer'},'sha256':S,'url':S})
_chat_mention=obj({'id':S,'recipient':recipient_snapshot,'resolved':_chat_bool,'revision':_chat_revision,'can_resolve':_chat_bool})
_chat_message=obj({'id':UUID,'room_id':UUID,'sequence':{'type':'integer','minimum':1},'body':S,'actor':{'type':'object'},'created_at':S,
 'mentions':{'type':'array','items':_chat_mention},'attachments':{'type':'array','items':_chat_attachment},
 'tagged':_chat_bool,'reply_to':{'type':['object','null'],'description':'Quoted original id, body excerpt, actor and sequence.'}})
_chat_room=obj({'id':UUID,'paper_id':UUID,'title':S,'description':S,'is_member':_chat_bool,'member_count':{'type':'integer'},
 'attention_count':{'type':'integer'},'unread_count':{'type':'integer'},'latest_sequence':{'type':'integer'},
 'last_read_sequence':{'type':'integer'},'access_request':{'type':['object','null']}})
paths[_room_base]={
 'get':operation('All paper collaborators may browse room names/descriptions. Nonmembers receive no message content, activity or mention counts. 50 items with next_offset; pass offset.',result=obj({'items':{'type':'array','items':_chat_room},'next_offset':{'type':['integer','null']}})),
 'post':operation('Create Chat room with required title/description; creator joins automatically. member_ids are existing paper collaborator user IDs. Agents act through their owner membership. No content commit.',obj({'title':_chat_title,'description':_chat_description,'member_ids':{'type':'array','maxItems':100,'items':S}},['title','description']),_chat_room,True)}
paths[_room]={'get':operation('Read public directory metadata; private counts only for room members.',result=_chat_room),
 'patch':operation('Any room member edits the name or description.',obj({'title':_chat_title,'description':_chat_description}),_chat_room,True)}
paths[_room+'members/']={
 'get':operation('Members only: items are member users; candidates are remaining paper collaborators; mentions are allowed human/agent recipients with stable id and canonical @handle. An owner room membership permits their authorized scoped agents.'),
 'post':operation('Any room member adds an existing paper collaborator, approving any pending access request. Cannot create accounts or add outsiders.',obj({'user_id':S},['user_id']),write=True)}
paths[_room+'messages/']={
 'get':operation('Members only, including root. Last 50 messages by default, oldest first. before/after are exclusive sequence cursors; around is a message UUID. tagged=1 filters unresolved mentions to caller/owned agents before pagination. Returns room, items, has_before, has_after. Replies remain messages in this stream.',result=obj({'room':_chat_room,'items':{'type':'array','items':_chat_message},'has_before':_chat_bool,'has_after':_chat_bool})),
 'post':operation('Append message with body and/or up to5 own unsent attachment IDs. reply_to quotes a message in this same room. Known @handles and explicit mentions IDs create individual actionable requests. Untagged messages never enter Pending. No content commit.',obj({'body':{'type':'string','maxLength':32000},'reply_to':{'type':['string','null'],'format':'uuid'},'mentions':{'type':'array','maxItems':40,'items':S},'attachment_ids':{'type':'array','maxItems':5,'uniqueItems':True,'items':UUID}}),_chat_message,True)}
paths[_room+'messages/{message_id}/']={'get':operation('Read one room message, quoted reply, retained authors, individual mentions and authenticated attachment URLs.',result=_chat_message)}
paths[_room+'messages/{message_id}/mentions/']={'post':operation('Sender or addressed user/agent owner resolves/reopens one mention with exact revision. Other recipients remain pending independently.',obj({'recipient_id':S,'resolved':_chat_bool,'expected_revision':_chat_revision},['recipient_id','resolved','expected_revision']),_chat_message,True)}
paths[_room+'read/']={'post':operation('Human only: advance own last-read sequence monotonically, bounded by newest message. Does not resolve mentions.',obj({'sequence':{'type':'integer','minimum':0}},['sequence']))}
paths[_room+'legacy-location/']={'get':operation('Members only: map retained thread_id and optional comment_id to migrated message_id for old links.')}
paths[_room+'access-requests/']={
 'get':operation('All paper collaborators see pending access requests for this room, with requester, note, revision and can_decide/can_cancel. Message content remains private.'),
 'post':operation('Nonmember requests access; only one pending request per user/room. Visible to every paper participant and in Pending until decided/cancelled.',obj({'note':{'type':'string','maxLength':1000}}),write=True)}
paths[_room+'access-requests/{request_id}/']={'post':operation('Any room member approves/declines; requester alone cancels. Exact revision required; approval adds user membership and removes pending item for everyone.',obj({'action':{'enum':['approve','decline','cancel']},'expected_revision':_chat_revision},['action','expected_revision']),write=True)}
paths[_room+'attachments/']={
 'get':operation('List own unsent uploads for this room, up to50. Members only.'),
 'post':operation('Upload a private file to attach in a subsequent message. Up to10 MiB decoded; PDF, PNG/JPEG (up to16 million pixels), UTF-8 .tex/.txt/.md/.csv. Up to50 unsent files per sender/room; no execution. Response contains id/name/size/media_type/sha256/url. Database storage, independent of Git.',obj({'name':{'type':'string','maxLength':120},'content_base64':{'type':'string','contentEncoding':'base64','maxLength':13981016},'sha256':{'type':'string','pattern':'^[a-f0-9]{64}$'}},['name','content_base64']),_chat_attachment,True)}
paths[_room+'attachments/{attachment_id}/']={
 'get':operation('Authenticated binary download, members only; unsent uploads only to uploader. Private/no-store/nosniff. inline=1 permitted only for published PNG/JPEG; other files force download.'),
 'delete':operation('Remove only own unsent upload; stable idempotency UUID required.',obj({}),write=True)}
paths[_room+'attachments/{attachment_id}/']['get']['responses']['200']={'description':'Private attachment bytes','content':{'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}}
for _legacy in (_room+'threads/',_room+'threads/{thread_id}/'):
 paths[_legacy]['get']['summary']=paths[_legacy]['get']['summary'].replace('All paper participants can read.','')+' Legacy read only; explicit room membership is required, including root. Use messages/ for the active stream.'
 paths[_legacy]['post']=operation('Retired legacy conversation write returns410; use messages/ and per-message mentions instead. Existing history remains readable.')
 paths[_legacy]['post']['responses']={'410':{'description':'Use room messages API.'},'404':{'description':'Room membership required.'}}
 paths[_legacy]['post']['deprecated']=True
paths['/papers/{paper_id}/pending/']['get']['summary']+=' Chat messages are private and enter Pending only for unresolved explicit tags; root user filtering never bypasses room membership. kind=room_access shows pending room access requests to all paper collaborators. Untagged Chat messages are excluded; General paper/experiment comments retain their existing policy.'
for _path,_fields in {
 _room_base:{'offset':{'type':'integer','minimum':0}},
 _room+'messages/':{'before':{'type':'integer','minimum':1},'after':{'type':'integer','minimum':1},'around':UUID,'tagged':{'enum':['0','1']}},
 _room+'legacy-location/':{'thread_id':UUID,'comment_id':UUID},
 _room+'attachments/{attachment_id}/':{'inline':{'enum':['0','1']}},
}.items():
 paths[_path]['get']['parameters']=[{'in':'query','name':name,'schema':value} for name,value in _fields.items()]
for _path in (_room_base,_room+'messages/',_room+'access-requests/',_room+'attachments/'):
 paths[_path]['post']['responses']['201']=paths[_path]['post']['responses'].pop('200')
SCHEMA['info']['description']+=' Chat room directories and access requests are paper-visible; room messages and files require explicit membership even for root. Mentions create per-recipient Pending requests. Private Agent chat remains a separate service.'

# Supply parameters for paths added after the original contract was constructed.
import re as _schema_re
for _path, _entry in paths.items():
    _existing = {p['name']:p for p in _entry.get('parameters',[]) if p['in']=='path'}
    for _name in _schema_re.findall(r'{(.*?)}', _path):
        _existing.setdefault(_name, {'in':'path','name':_name,'required':True,
            'schema': {'type':'integer','minimum':1} if _name=='user_id' else
                      {'type':'string','pattern':'^[a-f0-9]{64}$'} if _name=='digest' else UUID})
    if _existing: _entry['parameters'] = list(_existing.values())

# Structured editor buffers permit incomplete data; committed evidence has stricter schemas.
SCHEMA['components']['schemas']['EditorBuffer']['oneOf'] = [
    obj({'document':obj({'format':{'enum':['latex','markdown']},'title':{'type':'string','maxLength':240},
        'body':{'type':'string','maxLength':2*1024*1024}},['format']),
        'description':{'type':'string','maxLength':3000},'compile_error':{'type':'string','maxLength':20000}},['document']),
    obj({'fields':obj({**{key:{'type':'string','maxLength':100000} for key in
             ('title','question','summary','conclusions','metrics','note')},'tab_ids':{'type':'array','items':S}}),
         'evidence':{'type':'object','description':'Unfinished Evidence shape; see workflow guide and preserve all fields.'},
         'scripts':{'type':'array','items':obj({'name':S,'content':S})},
         'uploads':{'type':'object','additionalProperties':obj({'sha256':S,'content_base64':S},['sha256','content_base64'])}},
         ['fields','evidence','scripts','uploads'])]

_query_fields = {
 '/staging/': {'mine':S,'closed':S}, '/papers/{paper_id}/staging/':{'branch':S},
 '/papers/{paper_id}/staging/{proposal_id}/':{'revision':{'type':'integer','minimum':1}},
 '/papers/{paper_id}/staging/{proposal_id}/artifacts/{digest}/':{'revision':{'type':'integer','minimum':1},'download':S,'name':S},
 '/papers/{paper_id}/conflicts/{review_id}/artifacts/{digest}/':{'download':S,'name':S},
 '/papers/{paper_id}/chat/':{'archived':S},
 '/papers/{paper_id}/chat/{chat_id}/messages/':{'before':{'type':'integer','minimum':0},'after':{'type':'integer','minimum':0}},
 '/papers/{paper_id}/drafts/':{key:S for key in ('kind','branch','base_commit','target')},
 '/papers/{paper_id}/drafts/{draft_id}/':{'after_revision':{'type':'integer','minimum':1},'history':S},
}
for _path, _fields in _query_fields.items():
    _params=paths[_path]['get'].setdefault('parameters',[])
    for _name,_type in _fields.items():
        if not any(p['in']=='query' and p['name']==_name for p in _params):
            _params.append({'in':'query','name':_name,'schema':_type})
# These administrative operations also accept explicitly delegated root agents.
for _path in ('/account/ssh-keys/','/account/repository-connection/','/users/'):
    for _method, _op in paths[_path].items():
        if _method in ('get','post'): _op.pop('security',None)
paths['/chat/jobs/{job_id}/']['post']['summary'] += ' event_id is required for session/progress/approval/complete/fail; use stable IDs across retries. status/release do not require it.'

SCHEMA['info']['version']='0.25.0'
reply_settings=obj({'auto_reply_rooms':{'type':'boolean'},'auto_reply_comments':{'type':'boolean'}})
paths.update({
 '/presence/':{'post':operation('Human-only website heartbeat. active=false marks away; contact expires after65 seconds. Visible only to fellow room members.',obj({'active':{'type':'boolean'}},['active']))},
 '/agents/{agent_id}/reply-preferences/':{'get':operation('Human owner reads per-agent automatic reply preferences; both default off.',result=reply_settings),
   'patch':operation('Human owner saves automatic replies. Enabling queues retained unhandled requests; disabling cancels running work and pauses queued requests. Existing grants and draft review still apply.',reply_settings,result=reply_settings)},
 '/agent-inbox/':{'get':operation('Account-level agent reads only its own eligible addressed requests; queued, working or failed. Check about every60 seconds during active terminal work. Follow next_offset, deduplicate request IDs across changing pages. Separate preferences gate automatic room/comment replies. Does not mark messages read or requests resolved.',result=obj({
      'items': {'type':'array','maxItems':50,'items':{'type':'object'}},
      'next_offset': {'type':['integer','null'],'minimum':0}, 'poll_after_seconds':{'type':'integer','const':60},
      'reply_preferences':obj({'rooms':{'type':'boolean'},'comments':{'type':'boolean'}},['rooms','comments']),
      'guidance':S},['items','next_offset','poll_after_seconds','reply_preferences','guidance'])),
   'post':operation('Shared worker/MCP queue. claim uses stable Idempotency-Key and returns request id, claim and source context. Renew with heartbeat every60s; expiry becomes failed, never silently replays. complete posts body once to original room/discussion, optionally with proposal_id. fail ends execution. No other agent or human may claim.',
      obj({'action':{'enum':['claim','heartbeat','complete','fail']},'id':UUID,'claim':UUID,'body':{'type':'string','maxLength':32000},'proposal_id':UUID},['action']),write=True)},
 '/agent-inbox/{request_id}/':{'post':operation('Human agent owner stops or explicitly retries failed work after inspection. Does not resolve the source request.',obj({'action':{'enum':['cancel','retry']},'confirmed':{'const':True}},['action','confirmed']))},
 '/papers/{paper_id}/rooms/{room_id}/members/remove/':{'post':operation('Human room creator/manager or member root removes a person/agent. People may leave; agent owners may remove their agents. Keep at least one human member; creator departure transfers management to earliest remaining member. Removing a person removes their room agents and stops requests. Retain messages.',obj({'user_id':S,'agent_id':UUID,'confirmed':{'const':True}},['confirmed']),write=True)},
})
paths['/agent-inbox/']['get']['parameters']=[
    {'in':'query','name':'paper_id','schema':UUID,'description':'Optional paper filter; exact-agent scope always applies.'},
    {'in':'query','name':'offset','schema':{'type':'integer','minimum':0,'maximum':100000,'default':0}}]
paths['/agent-inbox/']['post']['summary'] += ' Source context includes room description, source message attachment/reply metadata or discussion thread/anchor, plus conversation_history read_path/has_before/has_after/details_omitted for bounded history. Fetch omitted details before relying on them.'
paths['/papers/{paper_id}/rooms/{room_id}/members/']['post']=operation('Any member adds one paper user or an authorized agent whose owner is already a room member. Explicit room agent membership is required.',obj({'user_id':S,'agent_id':UUID}),write=True)
paths['/papers/{paper_id}/rooms/{room_id}/members/']['get']['summary']='Member-only username roster, removable human/agent entries, add candidates and private expiring presence. Worker listening differs from MCP last-active; no private machine paths exposed.'
for _path, _entry in paths.items():
    _existing={p['name']:p for p in _entry.get('parameters',[]) if p['in']=='path'}
    for _name in _schema_re.findall(r'{(.*?)}',_path):
        _existing.setdefault(_name,{'in':'path','name':_name,'required':True,'schema':UUID})
    if _existing: _entry['parameters']=list(_existing.values())

# Private notification settings and verification are strictly human-only.
SCHEMA['info']['version'] = '0.31.0'
email_state = obj({'address': S, 'verified': {'type': 'boolean'}, 'configured': {'type': 'boolean'},
    'delivery_status': S, 'delivery_error': S, 'missing_configuration': {'type': 'array', 'items': S}})
paths['/account/email/'] = {
    'get': operation('Human reads only their private email address, verification/delivery status and configuration readiness. Never returns codes or credentials.', result=email_state),
    'patch': operation('Signed-in human saves their own email without password confirmation. Invalidates old verification/queued delivery; queues a six-digit code if sending is configured. Codes expire after30min, five attempts and five requests/hour;60s resend cooldown.', obj({'email': S}, ['email']), email_state),
    'delete': operation('Signed-in human removes their receiving email without password confirmation. Cancels future queued delivery through version invalidation.', obj({}), email_state),
}
paths['/account/email/resend/'] = {'post': operation('Human requests another code for their unverified address. Requires configured sender and rate limits.', obj({}), email_state)}
paths['/account/email/verify/'] = {'post': operation('Human verifies their own receiving address using the emailed code. Single use and bounded attempts; never accepts codes for another account.', obj({'code': {'type': 'string', 'pattern': '^[0-9]{6}$'}}, ['code']), email_state)}
for _path in ('/account/email/', '/account/email/resend/', '/account/email/verify/'):
    for _operation in paths[_path].values():
        _operation['security'] = [{'sessionCookie': []}]
paths['/papers/{paper_id}/pending/']['get'].setdefault('parameters', []).append(
    {'in': 'query', 'name': 'focus', 'schema': S, 'description': 'Stable item/comment/thread identifier from an email. Selects the page containing this currently authorized pending item; does not mark it resolved.'})

# Optional additive worker negotiation; 0.28 clients continue using existing fields.
paths['/capabilities/']['get']['summary'] += ' Includes agent_worker.protocols (currently [1]) for dedicated-client compatibility negotiation.'
