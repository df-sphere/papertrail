import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import {
  readFileSync,
  writeFileSync,
  mkdtempSync,
  mkdirSync,
  rmSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
process.env.PLAYWRIGHT_BROWSERS_PATH ||= resolve(app, ".runtime/browsers");
const { chromium } = await import("playwright");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-agent-inbox-"));
const out = resolve(app, "test-results");
mkdirSync(out, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_FRONTEND_ROOT: process.env.PAPER_FRONTEND_ROOT || resolve(app, "frontend/dist"),
  PAPER_PRODUCTION: "0",
  PAPER_DEMO_LOGIN: "1",
};
delete env.PGDATABASE;
let browser,
  server,
  page,
  log = "",
  count = 0;
const errors = [];
async function check(label, fn) {
  await fn();
  count++;
  console.log("PASS " + label);
}
async function until(fn) {
  for (let i = 0; i < 400; i++) {
    if (await fn()) return;
    await new Promise((r) => setTimeout(r, 150));
  }
  throw Error("Condition did not become true");
}
try {
  for (const args of [["migrate", "--noinput"], ["seed_demo"]])
    execFileSync(python, ["manage.py", ...args], {
      cwd: app,
      env,
      stdio: "pipe",
    });
  const fixture = JSON.parse(
    readFileSync(resolve(runtime, "demo-access.json"), "utf8"),
  );
  const probe = createServer();
  await new Promise((r) => probe.listen(0, "127.0.0.1", r));
  const port = probe.address().port;
  await new Promise((r) => probe.close(r));
  const base = `http://127.0.0.1:${port}`;
  server = spawn(
    python,
    [
      "-m",
      "uvicorn",
      "config.asgi:application",
      "--host",
      "127.0.0.1",
      "--port",
      String(port),
    ],
    { cwd: app, env, stdio: ["ignore", "pipe", "pipe"] },
  );
  server.stdout.on("data", (d) => (log += d));
  server.stderr.on("data", (d) => (log += d));
  await until(async () => {
    try {
      return (await fetch(base + "/api/session/")).ok;
    } catch {
      return false;
    }
  });
  browser = await chromium.launch({ headless: true });
  async function api(context, path, method = "GET", body, status = 200) {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const r = await context.request.fetch(base + "/api/" + path, {
      method,
      data: body,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": crypto.randomUUID() },
    });
    const value = await r.json();
    assert.equal(r.status(), status, JSON.stringify(value));
    return value;
  }
  async function user(username) {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 1050 },
    });
    await api(context, "login/", "POST", {
      username,
      password: fixture[username],
    });
    const ui = await context.newPage();
    ui.on("pageerror", (e) => errors.push(e.message));
    await ui.goto(base);
    await ui.locator("#paper-switch").selectOption(fixture.paper_ids[0]);
    return { context, ui };
  }
  const alice = await user("alice"),
    root = await user("root"),
    prof = await user("professor");
  page = alice.ui;
  const pid = fixture.paper_ids[0],
    rooms = `papers/${pid}/rooms/`;
  const before = (await api(alice.context, `papers/${pid}/branches/`)).map(
    (b) => [b.name, b.head],
  );
  const participants = await api(alice.context, `papers/${pid}/participants/`);
  const professor = participants.find(
    (p) => p.username === "professor" && p.kind === "user",
  );
  assert.ok(professor);
  const nav = (ui, name) =>
    ui
      .locator(".sidebar nav")
      .getByRole("button", { name: new RegExp("^" + name + "(?:\\s|$)") });
  const selectRoom = async (ui, name) => {
    await nav(ui, "Chat").click();
    await ui.locator(".chat-room-entry").filter({ hasText: name }).click();
    await ui
      .locator(".chat-room-heading")
      .getByRole("heading", { name, exact: true })
      .waitFor();
  };

  const agent = await api(alice.context,'agents/','POST',{name:'sqr_chat',paper_ids:[pid]},201);
  async function bot(path, method='GET',body){
    const result=await alice.context.request.fetch(base+'/api/'+path,{method,data:body,headers:{Authorization:'Bearer '+agent.token,'Idempotency-Key':crypto.randomUUID()}});
    assert.equal(result.status(),200,await result.text());return result.json();
  }
  const room=await api(alice.context,rooms,'POST',{title:'Automation lab',description:'Synthetic request workflow',member_ids:[professor.id.replace('human:','')]},201);
  const prefix=rooms+room.id+'/';
  await check('username roster, presence and explicit agent addition',async()=>{
    await selectRoom(page,'Automation lab');
    await page.getByRole('button',{name:/^Members \(/}).click();
    const panel=page.getByRole('region',{name:'Room members'});
    await panel.getByText('alice',{exact:true}).waitFor();
    assert.equal(await panel.getByText('Alice Morgan',{exact:true}).count(),0);
    await panel.getByText('Online',{exact:true}).first().waitFor();
    await panel.getByLabel('Add an agent',{exact:true}).selectOption(agent.id);
    await panel.getByRole('button',{name:'Add agent',exact:true}).click();
    await panel.locator('li').getByText('sqr_chat (alice)',{exact:true}).waitFor();
    assert.equal((await api(alice.context,prefix+'members/')).agents.length,1);
  });
  await check('per-agent preferences persist through reload',async()=>{
    await page.getByRole('button',{name:'Account & agents · Preferences',exact:true}).click();
    const account=page.getByRole('dialog',{name:'Account & agents',exact:true});
    const row=account.locator('.agent-row').filter({hasText:'sqr_chat'});
    const checkbox=row.getByRole('checkbox',{name:'Respond to human mentions and direct replies in Chat rooms'});
    assert.equal(await checkbox.isChecked(),false);await checkbox.check();
    await until(async()=>(await api(alice.context,`agents/${agent.id}/reply-preferences/`)).auto_reply_rooms);
    await page.reload();await page.getByRole('button',{name:'Account & agents · Preferences',exact:true}).click();
    await account.waitFor();assert.equal(await checkbox.isChecked(),true);
    assert.equal(await row.getByRole('checkbox',{name:'Respond to paper and experiment comments addressed to this agent'}).isChecked(),false);
    await account.getByRole('button',{name:'Close',exact:true}).click();
  });
  let message,claimed;
  await check('queued, working and replied feedback updates beside the message',async()=>{
    await selectRoom(page,'Automation lab');
    const roster=await api(alice.context,prefix+'members/');const mention=roster.mentions.find(m=>m.id==='agent:'+agent.id);
    await page.locator('#room-message-input').fill('@'+mention.handle+' Please inspect this result');
    await page.getByRole('button',{name:'Send',exact:true}).click();
    await page.getByLabel('Agent response status').getByText(/Queued/).waitFor();
    claimed=(await bot('agent-inbox/','POST',{action:'claim'})).request;
    assert.ok(claimed);await page.getByLabel('Agent response status').getByText(/Working/).waitFor();
    const result=await bot('agent-inbox/','POST',{action:'complete',id:claimed.id,claim:claimed.claim,body:'I inspected the result. Please review the explanation.'});
    assert.equal(result.status,'replied');
    await page.getByLabel('Agent response status').getByText(/Replied/).waitFor();
    await page.getByText('I inspected the result. Please review the explanation.',{exact:true}).waitFor();
    const stream=await api(alice.context,prefix+'messages/');message=stream.items[0];
    assert.equal(message.mentions[0].resolved,false);assert.equal(stream.items.length,2);
    assert.equal(await page.getByRole('button',{name:'Mark addressed for sqr_chat (alice)'}).count(),1);
    await page.screenshot({path:resolve(out,'agent-inbox-browser.png'),fullPage:true});
  });
  await check('room removal preserves messages and revokes reads',async()=>{
    await page.getByRole('button',{name:/^Members \(/}).click();
    const panel=page.getByRole('region',{name:'Room members'});
    async function removeFromRoom(label) {
      await panel.getByRole('button',{name:'Remove member',exact:true}).click();
      const dialog=page.getByRole('dialog',{name:'Remove a room member',exact:true});
      await dialog.getByRole('radio',{name:new RegExp('^'+label)}).check();
      await dialog.getByRole('button',{name:'Continue',exact:true}).click();
      await page.getByRole('dialog',{name:'Confirm member removal',exact:true}).getByRole('button',{name:'Confirm removal',exact:true}).click();
      await page.locator('.room-remove-dialog').waitFor({state:'hidden'});
    }
    await removeFromRoom('professor');
    await until(async()=>!(await api(prof.context,prefix)).is_member);
    await api(prof.context,prefix+'messages/','GET',undefined,404);
    await removeFromRoom('sqr_chat');
    await until(async()=>(await api(alice.context,prefix+'members/')).agents.length===0);
    const response=await alice.context.request.get(base+'/api/'+prefix+'messages/',{headers:{Authorization:'Bearer '+agent.token}});
    assert.equal(response.status(),404);assert.equal((await api(alice.context,prefix+'messages/')).items.length,2);
  });
  assert.deepEqual((await api(alice.context,`papers/${pid}/branches/`)).map(b=>[b.name,b.head]),before);
  assert.deepEqual(errors,[]);
  writeFileSync(resolve(out,'agent-inbox-browser.json'),JSON.stringify({passed:count,errors,contentHeadsUnchanged:true},null,2));
  console.log(`${count} browser workflows passed`);
} catch (error) {
  if (page)
    await page
      .screenshot({
        path: resolve(out, "agent-inbox-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
  throw error;
} finally {
  await browser?.close();
  if (server) {
    server.kill("SIGTERM");
    await new Promise((r) => {
      server.once("exit", r);
      setTimeout(r, 3000);
    });
  }
  writeFileSync(resolve(out, "agent-inbox-server.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
