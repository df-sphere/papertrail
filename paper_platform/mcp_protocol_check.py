"""Isolated browser-suite companion. Uses synthetic credentials supplied in env."""
import asyncio
import copy
import json
import os
from pathlib import Path
import sys
from uuid import uuid4
from mcp import Client
from mcp.client.stdio import StdioServerParameters


async def main():
    paper=os.environ['PAPER_TEST_PAPER'];branch='demo/charts'
    server=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('mcp_server.py'))],env={
        'PAPER_API_URL':os.environ['PAPER_API_URL'],'PAPER_API_TOKEN':os.environ['PAPER_API_TOKEN']})
    count=0
    async with Client(server,mode='legacy',read_timeout_seconds=60) as client:
        names={t.name for t in (await client.list_tools()).tools}
        assert {'papertrail_stage','papertrail_start_task','papertrail_start_merge','papertrail_request'} <= names
        async def call(name, arguments):
            nonlocal count
            result=await client.call_tool(name,arguments)
            assert not result.is_error, str(result)
            value=result.structured_content
            assert isinstance(value,dict),'Expected structured MCP tool output'
            count+=1
            return value
        async def api(path,method='GET',body=None):
            return await call('papertrail_request',{'path':path,'method':method,'body':body,
                'request_id':str(uuid4()) if method!='GET' else None})
        if os.environ.get('PAPER_TEST_MODE') == 'merge':
            source = await api(f'papers/{paper}/?branch=merge/source')
            target = await api(f'papers/{paper}/?branch=merge/target')
            started = await call('papertrail_start_merge', {'paper_id':paper,
                'source_branch':'merge/source','target_branch':'merge/target',
                'source_head':source['data']['id'],'target_head':target['data']['id'],
                'review_first':True,'request_id':str(uuid4()),'title':'Agent branch merge'})
            assert started['ok'], started
            row = started['data']
            for conflict in row['conflicts']:
                selected = await call('papertrail_task_action', {'paper_id':paper,'proposal_id':row['id'],
                    'action':'resolve','expected_revision':row['revision'], 'request_id':str(uuid4()),
                    'details':{'conflict_id':conflict['id'],'choice':'incoming'}})
                assert selected['ok'], selected
                row = selected['data']
            ready = await call('papertrail_task_action', {'paper_id':paper,'proposal_id':row['id'],
                'action':'submit','expected_revision':row['revision'],'request_id':str(uuid4())})
            assert ready['ok'], ready
            row = ready['data']
            denied = await call('papertrail_task_action', {'paper_id':paper,'proposal_id':row['id'],
                'action':'publish','expected_revision':row['revision'],'request_id':str(uuid4()),
                'details':{'expected_head':row['target_commit'],'expected_source':row['merge_source_commit'],
                           'confirmed':True,'note':'Must require human approval'}})
            assert denied['status']==403,denied
            bypass = await api(f'papers/{paper}/changes/','POST', {'branch':'merge/target',
                'expected_head':row['target_commit'],'note':'Task credential cannot escape',
                'command':{'type':'metadata','title':'Forbidden'}})
            assert bypass['status']==403,bypass
            print(json.dumps({'id':row['id'],'review_url':row['review_url'],'revision':row['revision'],
                'status':row['status'],'target_commit':row['target_commit'],
                'merge_source_commit':row['merge_source_commit'],'protocol_calls':count}))
            return
        head=await api(f'papers/{paper}/?branch={branch}')
        assert head['ok'],head
        source=head['data'];before=source['id']
        mode=os.environ.get('PAPER_TEST_MODE','review')
        row=await call('papertrail_start_task',{'paper_id':paper,'title':'MCP reviewed experiment package' if mode=='review' else 'MCP direct update',
            'branch':branch,'expected_head':before,'review_first':mode=='review','request_id':str(uuid4())})
        assert row['ok'],row
        row=row['data']
        async def stage(commands):
            nonlocal row
            value=await call('papertrail_stage',{'paper_id':paper,'proposal_id':row['id'],
                'expected_revision':row['revision'],'commands':commands,'request_id':str(uuid4())})
            assert value['ok'],value
            row=value['data']
        async def action(action,details=None):
            nonlocal row
            value=await call('papertrail_task_action',{'paper_id':paper,'proposal_id':row['id'],
                'action':action,'expected_revision':row['revision'],'details':details or {},'request_id':str(uuid4())})
            if value['ok']:row=value['data']
            return value
        if mode=='review':
            await stage([{'type':'paper','document':{'format':'markdown','title':'MCP reviewed paper',
                'body':'## Results\nSynthetic example only. Compare the staged figures and reproduction recipe.'}},
                {'type':'tab','title':'MCP Results'}])
            section=next(s['id'] for s in row['state']['tabs'].values() if s['title']=='MCP Results')
            evidence=next(e for e in source['state']['experiments'].values() if e.get('evidence'))
            experiment={k:copy.deepcopy(evidence[k]) for k in ('question','summary','conclusions','metrics','scripts','evidence') if k in evidence}
            experiment.update(type='experiment',title='MCP staged comparison',tab_ids=[section])
            await stage([experiment])
            run=await action('run',{'run':{'id':str(uuid4()),'status':'completed','title':'Synthetic protocol fixture',
                'command':'fixture, no cluster job submitted','environment':'Test data','job_id':'synthetic-only',
                'location':'test fixture','summary':'Copied example artifacts for a protocol test; no scientific measurements.'}})
            assert run['ok'],run
            assert (await action('submit'))['ok']
            denied=await action('publish',{'expected_head':before,'confirmed':True,'note':'Agent cannot approve itself'})
            assert denied['status']==403,denied
            bypass=await api(f'papers/{paper}/changes/','POST',{'branch':branch,'expected_head':before,
                'note':'Forbidden escape','command':{'type':'metadata','title':'Must not publish'}})
            assert bypass['status']==403,bypass
            unchanged=await api(f'papers/{paper}/?branch={branch}')
            assert unchanged['data']['id']==before
        else:
            await stage([{'type':'metadata','title':'Authorized direct MCP update'}])
            result=await action('publish',{'expected_head':before,'confirmed':True,'note':'Authorized direct update'})
            if mode=='required':assert result['status']==403,result
            else:assert result['ok'] and row['status']=='published',result
        print(json.dumps({'id':row['id'],'paper':paper,'review_url':row['review_url'],'revision':row['revision'],
            'status':row['status'],'base_commit':before,'mode':mode,'protocol_calls':count}))


if __name__=='__main__':asyncio.run(main())
