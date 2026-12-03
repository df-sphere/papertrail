import assert from 'node:assert/strict';
import {execFileSync,spawn} from 'node:child_process';
import {readFileSync,writeFileSync,mkdtempSync,mkdirSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {createRequire} from 'node:module';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'node:net';
const app=resolve(dirname(fileURLToPath(import.meta.url)),'..');
process.env.PLAYWRIGHT_BROWSERS_PATH=resolve(app,'.runtime/browsers');
const {chromium}=createRequire(resolve(app,'frontend/package.json'))('playwright');
const runtime=mkdtempSync(resolve(tmpdir(),'paper-history-removal-')),output=resolve(app,'test-results');mkdirSync(output,{recursive:true});
const python=resolve(app,'.venv/bin/python'),env={...process.env,PAPER_RUNTIME:runtime,PAPER_FRONTEND_ROOT:resolve(app,'.runtime/history-dist'),PAPER_DEMO_LOGIN:'1',PAPER_PRODUCTION:'0'};delete env.PGDATABASE;
const report={version:'0.24.1',checks:[],findings:[],live_data_writes:false};let server,browser,page,log='';
async function until(fn){for(let i=0;i<300;i++){if(await fn())return;await new Promise(r=>setTimeout(r,100));}throw Error('Audit condition not reached');}
try{
 for(const args of [['migrate','--noinput'],['seed_demo']])execFileSync(python,['manage.py',...args],{cwd:app,env,stdio:'pipe',timeout:120000});
 const fixture=JSON.parse(readFileSync(resolve(runtime,'demo-access.json'),'utf8'));
 const probe=createServer();await new Promise(r=>probe.listen(0,'127.0.0.1',r));const port=probe.address().port;await new Promise(r=>probe.close(r));const base=`http://127.0.0.1:${port}`;
 server=spawn(python,['-m','uvicorn','config.asgi:application','--host','127.0.0.1','--port',String(port),'--no-access-log'],{cwd:app,env,stdio:['ignore','pipe','pipe']});server.stdout.on('data',d=>log+=d);server.stderr.on('data',d=>log+=d);
 await until(async()=>{try{return(await fetch(base+'/api/session/')).ok;}catch{return false;}});
 browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1050}});
 async function api(path,method='GET',data,status=200){const csrf=(await(await context.request.get(base+'/api/session/')).json()).csrf;const r=await context.request.fetch(base+'/api/'+path,{method,data,headers:{'X-CSRFToken':csrf,'Idempotency-Key':crypto.randomUUID()}});const v=await r.json();assert.equal(r.status(),status,JSON.stringify(v));return v;}
 await api('login/','POST',{username:'root',password:fixture.root});
 const pid=fixture.paper_ids[0],prefix=`papers/${pid}/`,original=await api(prefix),taskA=Object.values(original.state.tasks)[0];
 const second=await api(prefix+'changes/','POST',{branch:'master',expected_head:original.id,note:'Audit: second task',command:{type:'task',title:'Second audit task',owner:'root'}});
 const taskB=Object.values(second.state.tasks).find(t=>t.id!==taskA.id);
 const done=await api(prefix+'changes/','POST',{branch:'master',expected_head:second.id,note:'Audit: first task completed',command:{type:'task',id:taskA.id,title:taskA.title,owner:taskA.owner,status:'done'}});
 const root=(await api(prefix+'participants/')).find(p=>p.kind==='user'&&p.username==='root');
 const comment=await api(prefix+'discussions/','POST',{branch:'master',commit_id:done.id,command:{type:'comment',body:'Audit: request on first task',target:{kind:'task',id:taskA.id},recipient:{kind:'user',id:root.id}}});
 const heads=(await api(prefix+'branches/')).map(b=>[b.name,b.head]);
 const exported=await api(prefix+'export/');
 page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(base);await page.locator('#paper-switch').selectOption(pid);
 const nav=name=>page.locator('.sidebar nav').getByRole('button',{name:new RegExp('^'+name+'(?:\\s|$)')});
 await nav('History').click();
 async function noTaskList(){
  await page.getByRole('heading',{name:'A traceable research record'}).waitFor();
  assert.equal(await page.getByText(/Tasks in this commit/).count(),0);
  assert.equal(await page.locator('article.task').count(),0);
  assert.equal(await page.getByRole('button',{name:'Discuss task',exact:true}).count(),0);
 }
 await noTaskList();report.checks.push('History omits task list at the current commit');
 for(const selected of [original,done]){
  await page.locator('.graph-row').filter({hasText:selected.id.slice(0,8)}).click();
  await until(async()=>(await page.locator('.history-checkout strong').innerText()).includes(selected.id.slice(0,8)));
  await noTaskList();
 }
 report.checks.push('History omits task list when selecting older and newer commits');
 const old=await api(prefix+'?branch=master&commit='+original.id);
 assert.equal(old.state.tasks[taskA.id].status,'open');
 assert.equal((await api(prefix)).state.tasks[taskA.id].status,'done');
 assert.deepEqual(await api(prefix+'export/'),exported);
 report.checks.push('Saved task snapshots and complete history export are unchanged');
 await nav('Pending').click();
 await page.locator('.action-item').filter({hasText:'Audit: request on first task'}).getByRole('button',{name:'Open discussion',exact:true}).click();
 await page.locator('.selected-thread').getByText('Audit: request on first task',{exact:true}).waitFor();
 await noTaskList();
 report.checks.push('Existing task-comment requests still open from Pending');
 await nav('History').click();await noTaskList();
 await page.screenshot({path:resolve(output,'history-tasks-removed.png'),fullPage:true});
 assert.deepEqual((await api(prefix+'branches/')).map(b=>[b.name,b.head]),heads);
 assert.deepEqual(errors,[]);report.checks.push('No content head changes or JavaScript errors');
}finally{await browser?.close();if(server){server.kill('SIGTERM');await new Promise(r=>{server.once('exit',r);setTimeout(r,3000);});}writeFileSync(resolve(output,'history-tasks-removal-server.log'),log);writeFileSync(resolve(output,'history-tasks-removal.json'),JSON.stringify(report,null,2));rmSync(runtime,{recursive:true,force:true});console.log(JSON.stringify(report));}
