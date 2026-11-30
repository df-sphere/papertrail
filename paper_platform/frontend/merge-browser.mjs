import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import {
  readFileSync,
  writeFileSync,
  mkdtempSync,
  mkdirSync,
  symlinkSync,
  rmSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
import { chromium } from "playwright";
const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-merge-browser-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const latexRoot = resolve(runtime, "latex");
mkdirSync(latexRoot);
for (const name of ["bin", "cache"])
  symlinkSync(resolve(app, ".runtime/latex", name), resolve(latexRoot, name));
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_LATEX_ROOT: latexRoot,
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
  for (let i = 0; i < 100; i++) {
    if (await fn()) return;
    await new Promise((r) => setTimeout(r, 150));
  }
  throw Error("Condition did not become true");
}
try {
  for (const args of [
    ["migrate", "--noinput"],
    ["seed_demo"],
    ["seed_chart_demo"],
    ["seed_table_demo"],
  ])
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
    ["manage.py", "runserver", `127.0.0.1:${port}`, "--noreload"],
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
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1050 },
  });
  async function api(ctx, path, method = "GET", body) {
    const csrf = (await (await ctx.request.get(base + "/api/session/")).json())
      .csrf;
    const response = await ctx.request.fetch(base + "/api/" + path, {
      method,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": crypto.randomUUID() },
      data: body,
    });
    const value = await response.json();
    assert.ok(response.ok(), JSON.stringify(value));
    return value;
  }
  async function login(ctx, username) {
    await api(ctx, "login/", "POST", { username, password: fixture[username] });
  }
  await login(context, "alice");
  const root = await browser.newContext();
  await login(root, "root");
  const pid = fixture.paper_ids[0],
    path = `papers/${pid}/`;
  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));

  const dialog = () => page.getByRole("dialog", {name: "Branch merge workspace", exact: true});
  const head = branch => api(context, path + "?branch=" + encodeURIComponent(branch));
  async function fork(name, from = "demo/charts") {
    const source = await head(from);
    await api(context, path + "branches/", "POST", {name, from_branch: from,
      base_commit: source.id, expected_head: source.id, note: "Synthetic merge fixture"});
  }
  async function change(branch, title, description) {
    const source = await head(branch);
    return api(context, path + "changes/", "POST", {branch, expected_head: source.id,
      note: "Synthetic merge fixture", command: {type: "metadata", title, description}});
  }
  await fork("merge/source"); await fork("merge/target");
  await change("merge/source", "Source title", "Source description");
  await change("merge/target", "Destination title", "Destination description");
  let humanReview, agentReview, masterReview;
  const savedDraft = await api(context, path + "staging/", "POST", {
    title:"Content draft outside merges", branch:"merge/target", expected_head:(await head("merge/target")).id, review_first:true,
  });
  await check("visible Merge branches action opens a pinned review with two conflicts", async () => {
    await page.goto(base);
    await page.getByRole("button", {name: "Merge branches", exact: true}).click();
    await dialog().getByLabel("Source branch", {exact: true}).selectOption("merge/source");
    await dialog().getByLabel("Destination branch", {exact: true}).selectOption("merge/target");
    await dialog().getByLabel("Merge review title", {exact: true}).fill("Human merge review");
    await dialog().getByRole("button", {name: "Start merge review", exact: true}).click();
    await dialog().getByRole("heading", {name: "Human merge review", exact: true}).waitFor();
    await dialog().getByText("Resolve conflict · 2 remaining", {exact: true}).waitFor();
    humanReview = new URL(page.url()).searchParams.get("staging");
    const row = await api(context, path + `staging/${humanReview}/`);
    assert.equal(row.merge_source_commit, (await head("merge/source")).id);
    assert.equal(row.target_commit, (await head("merge/target")).id);
  });
  await check("merge and draft lists stay separate through reopening and direct review links", async () => {
    await dialog().getByRole("button",{name:"Saved merge reviews",exact:true}).click();
    await dialog().getByRole("heading",{name:"Human merge review",exact:true}).waitFor();
    assert.equal(await dialog().getByRole("heading",{name:savedDraft.title,exact:true}).count(),0);
    assert.equal(await dialog().getByRole("button",{name:"New draft",exact:true}).count(),0);
    await dialog().getByRole("button",{name:"Close merge workspace",exact:true}).click();
    await page.getByRole("button",{name:"Tools · Agent staging",exact:true}).click();
    const drafts = page.getByRole("dialog",{name:"Staging workspace",exact:true});
    const card = drafts.locator("article.staging-item").filter({hasText:savedDraft.title});
    await card.getByRole("button",{name:"Open draft",exact:true}).click();
    await drafts.getByRole("heading",{name:savedDraft.title,exact:true}).waitFor();
    await drafts.getByRole("button",{name:"Saved drafts",exact:true}).click();
    await card.waitFor();
    assert.equal(await drafts.getByRole("heading",{name:"Human merge review",exact:true}).count(),0);
    assert.equal(await drafts.getByRole("button",{name:"Start merge review",exact:true}).count(),0);
    await page.goto(base+`/?paper=${pid}&staging=${humanReview}`);
    await dialog().getByText("Resolve conflict · 2 remaining",{exact:true}).waitFor();
    await dialog().getByRole("button",{name:"Saved merge reviews",exact:true}).click();
    await dialog().locator("article.staging-item").filter({hasText:"Human merge review"}).getByRole("button",{name:"Open merge review",exact:true}).click();
    await dialog().getByText("Resolve conflict · 2 remaining",{exact:true}).waitFor();
  });
  await check("sequential choices, combined text and revisiting a saved decision work", async () => {
    await dialog().getByRole("button", {name: "Use source", exact: true}).click();
    await dialog().getByText("Resolve conflict · 1 remaining", {exact: true}).waitFor();
    await dialog().getByLabel("Combined text", {exact: true}).fill("Reviewed title");
    await dialog().getByRole("button", {name: "Use combined text", exact: true}).click();
    await dialog().getByText("Resolve conflict · 0 remaining", {exact: true}).waitFor();
    await dialog().getByRole("button", {name: "Next conflict", exact: true}).click();
    assert.equal(await dialog().getByLabel("Combined text", {exact: true}).inputValue(), "Reviewed title");
    await dialog().getByRole("button", {name: "Previous conflict", exact: true}).click();
    assert.equal(await dialog().getByRole("button", {name: "Previous conflict", exact: true}).isDisabled(), true);
    const row = await api(context, path + `staging/${humanReview}/`);
    assert.equal(row.state.title, "Reviewed title");
    assert.equal(row.state.description, "Source description");
    assert.equal((await head("merge/target")).id, row.target_commit);
  });
  await check("validation failures remain beside the button on desktop and mobile and can be retried", async () => {
    const endpoint = base + "/api/" + path + `staging/${humanReview}/`;
    const before = await api(context, path + `staging/${humanReview}/`);
    const message = "Synthetic validation failure: LaTeX compile failed.\nTest compiler details.";
    await page.route(endpoint, route => {
      if (route.request().method() === "POST" && route.request().postDataJSON()?.action === "submit")
        return route.fulfill({status:400,contentType:"application/json",body:JSON.stringify({detail:message})});
      return route.continue();
    });
    try {
      for (const viewport of [{width:1440,height:1050},{width:420,height:900}]) {
        await page.setViewportSize(viewport);
        const button = dialog().getByRole("button", {name:"Validate for review",exact:true});
        await button.click();
        const local = dialog().locator(".staging-validation-error");
        await local.getByText("Validation failed", {exact:true}).waitFor();
        assert.match(await local.innerText(), /Test compiler details/);
        assert.equal(await dialog().locator(".banner.error").filter({hasText:message}).count(), 2);
        await until(() => local.evaluate(el => document.activeElement === el));
        assert.equal(await button.isEnabled(), true);
        for (const locator of [button, local]) {
          const rect = await locator.boundingBox(), bounds = await dialog().boundingBox();
          assert.ok(rect.y >= bounds.y && rect.y + rect.height <= bounds.y + bounds.height, "Error and validation button stay within the dialog viewport");
        }
        await page.screenshot({path:resolve(output,`validation-error-${viewport.width}.png`),fullPage:true});
      }
      const after = await api(context, path + `staging/${humanReview}/`);
      assert.equal(after.revision, before.revision);
      assert.equal((await head("merge/target")).id, before.target_commit);
    } finally {
      await page.unroute(endpoint);
      await page.setViewportSize({width:1440,height:1050});
    }
  });
  await check("merged evidence, source diff and compiled PDF are reviewable before any commit", async () => {
    await dialog().getByRole("button", {name: "Validate for review", exact: true}).click();
    await until(async () => (await api(context, path + `staging/${humanReview}/`)).status === "ready");
    const feedback = dialog().getByRole("status").filter({hasText: "Validation passed — ready to merge"});
    await feedback.waitFor();
    assert.equal(await dialog().locator(".staging-validation-error").count(), 0);
    assert.equal(await dialog().locator(".banner.error").count(), 0);
    assert.match(await feedback.innerText(), /enter a commit message/);
    await until(() => feedback.evaluate(el => document.activeElement === el));
    assert.equal(await dialog().getByRole("button", {name: "Validate for review", exact: true}).isDisabled(), true);
    await dialog().getByRole("button", {name: "Compile proposed paper", exact: true}).click();
    await dialog().getByText(/Proposed paper · revision/).waitFor();
    await until(async () => await dialog().locator(".chart-figure canvas").evaluateAll(nodes =>
      nodes.length >= 2 && nodes.every(n => n.width > 0)));
    await page.screenshot({path: resolve(output, "merge-review-desktop.png"), fullPage: true});
    await page.setViewportSize({width: 420, height: 900});
    assert.ok(await dialog().evaluate(el => el.scrollWidth <= el.clientWidth + 2));
    await page.screenshot({path: resolve(output, "merge-review-mobile.png"), fullPage: true});
    await page.setViewportSize({width: 1440, height: 1050});
  });
  await check("advancing source requires fresh comparison and clears old choices", async () => {
    await change("merge/source", "New source title", "New source description");
    await dialog().getByRole("button", {name: "Reload latest", exact: true}).click();
    await dialog().getByText(/A branch has advanced/).waitFor();
    assert.equal(await dialog().getByRole("button", {name: "Validate for review", exact: true}).isDisabled(), true);
    await dialog().getByRole("button", {name: "Refresh comparison", exact: true}).click();
    await dialog().getByText("Resolve conflict · 2 remaining", {exact: true}).waitFor();
    await dialog().getByRole("button", {name: "Close merge review", exact: true}).click();
    await dialog().getByRole("button", {name: "Close merge workspace", exact: true}).click();
  });
  await check("authenticated MCP resolves the shared review but cannot bypass requested human approval", async () => {
    const agent = await api(context, "agents/", "POST", {name: "Merge test agent", paper_ids: [pid]});
    await api(context, `agents/${agent.id}/permissions/`, "PATCH", {permissions: {conflicts: "allowed", merges: "allowed"}});
    try {
      agentReview = JSON.parse(execFileSync(resolve(app, ".runtime/mcp-venv/bin/python"), [resolve(app, "mcp_protocol_check.py")], {
        cwd: app, env: {...env, PAPER_API_URL: base, PAPER_API_TOKEN: agent.token, PAPER_TEST_PAPER: pid, PAPER_TEST_MODE: "merge"},
        encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], timeout: 120000,
      }));
    } catch (error) {
      writeFileSync(resolve(output, "merge-mcp-failure.log"), String(error.stderr || error.message));
      throw new Error("MCP merge integration failed; see test-results/merge-mcp-failure.log");
    }
    assert.equal(agentReview.status, "ready");
    assert.equal((await head("merge/target")).id, agentReview.target_commit);
    await page.goto(base + agentReview.review_url);
    await dialog().getByRole("heading", {name: "Agent branch merge", exact: true}).waitFor();
    await dialog().getByText("Resolve conflict · 0 remaining", {exact: true}).waitFor();
    await page.reload();
    await dialog().getByRole("heading", {name: "Agent branch merge", exact: true}).waitFor();
  });
  await check("destination owner approves agent choices and creates one two-parent merge", async () => {
    await dialog().getByLabel("Commit message", {exact: true}).fill("Review and merge synthetic source");
    await dialog().getByRole("checkbox", {name: /I reviewed revision/}).check();
    await dialog().getByRole("button", {name: "Approve and merge", exact: true}).click();
    await dialog().getByText(/Published in commit/).waitFor();
    const merged = await head("merge/target");
    assert.deepEqual(merged.parents, [agentReview.target_commit, agentReview.merge_source_commit]);
    assert.equal(merged.state.title, "New source title");
    assert.equal((await head("merge/source")).id, agentReview.merge_source_commit);
    await dialog().getByRole("button", {name: "Close merge workspace", exact: true}).click();
  });
  await check("proposing a merge to master exposes review without publication for a non-root user", async () => {
    await page.getByRole("button", {name: "Merge branches", exact: true}).click();
    await dialog().getByLabel("Source branch", {exact: true}).selectOption("merge/target");
    await dialog().getByLabel("Destination branch", {exact: true}).selectOption("master");
    await dialog().getByRole("button", {name: "Start merge review", exact: true}).click();
    await dialog().getByRole("heading", {name: "Merge merge/target into master", exact: true}).waitFor();
    assert.equal(await dialog().getByRole("button", {name: "Approve and merge", exact: true}).count(), 0);
    assert.equal(await dialog().getByLabel("Commit message", {exact: true}).count(), 0);
    const row = await api(root, path + "staging/" + new URL(page.url()).searchParams.get("staging") + "/");
    assert.equal(row.can_approve, true);
    masterReview = row;
  });
  await check("Alice sees validation success and the root approval handoff, including after reload", async () => {
    const reviewPath = path + `staging/${masterReview.id}/`;
    let current = await api(context, reviewPath);
    while (current.remaining) {
      const remaining = current.remaining;
      await dialog().getByRole("button", {name: "Use source", exact: true}).click();
      await until(async () => (await api(context, reviewPath)).remaining < remaining);
      current = await api(context, reviewPath);
    }
    await dialog().getByRole("button", {name: "Validate for review", exact: true}).click();
    const feedback = dialog().getByRole("status").filter({hasText: "Validation passed — awaiting root approval"});
    await feedback.waitFor();
    assert.match(await feedback.innerText(), /merge has not happened yet/);
    await until(() => feedback.evaluate(el => document.activeElement === el));
    assert.equal((await head("master")).id, masterReview.target_commit);
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await feedback.getByRole("button", {name: "Copy review link", exact: true}).click();
    await feedback.getByRole("button", {name: "Review link copied", exact: true}).waitFor();
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    assert.equal(new URL(copied).searchParams.get("staging"), masterReview.id);
    await page.reload();
    await dialog().getByRole("button", {name: "View next step", exact: true}).click();
    await until(() => feedback.evaluate(el => document.activeElement === el));
    await page.screenshot({path: resolve(output, "merge-awaiting-root.png"), fullPage: true});
    assert.equal(await dialog().getByRole("button", {name: "Approve and merge", exact: true}).count(), 0);
  });
  await check("root opens the same ready review and can complete the separate approval step", async () => {
    const rootPage = await root.newPage();
    rootPage.on("pageerror", e => errors.push(e.message));
    await rootPage.goto(base + masterReview.review_url);
    const review = rootPage.getByRole("dialog", {name: "Branch merge workspace", exact: true});
    await review.getByRole("button", {name: "View next step", exact: true}).click();
    await review.getByRole("status").filter({hasText: "Validation passed — ready to merge"}).waitFor();
    await review.getByLabel("Commit message", {exact: true}).fill("Root approves the synthetic merge");
    await review.getByRole("checkbox", {name: /I reviewed revision/}).check();
    await review.getByRole("button", {name: "Approve and merge", exact: true}).click();
    await review.getByText(/Published in commit/).waitFor();
    assert.notEqual((await head("master")).id, masterReview.target_commit);
    await rootPage.close();
  });
  await check("failed combined LaTeX can be repaired, previewed and merged in the same review", async () => {
    const tex = '\\documentclass{article}\n\\begin{document}\nIntroduction.\n\nResults.\n\nConclusion.\n\\end{document}\n';
    await fork("repair/base");
    const savePaper = async (branch, body) => api(context, path + "edit/", "POST", {
      branch, expected_head: (await head(branch)).id, note: "Synthetic manuscript",
      document: {title: "Merge repair test", format: "latex", body},
    });
    await savePaper("repair/base", tex);
    await fork("repair/source", "repair/base"); await fork("repair/target", "repair/base");
    await savePaper("repair/source", tex.replace("Results.", "Source results."));
    await savePaper("repair/target", tex.replace("Conclusion.", "Target conclusion."));
    const row = await api(context, path + "staging/", "POST", {title: "Repair merged paper", branch: "repair/target",
      expected_head: (await head("repair/target")).id, merge_source_branch: "repair/source",
      expected_source: (await head("repair/source")).id, review_first: true});
    await page.goto(base + row.review_url);
    const editor = () => dialog().locator(".staged-paper-editor");
    await dialog().getByRole("button", {name:"Edit merged paper",exact:true}).click();
    const combined = await editor().getByLabel("Paper source", {exact:true}).inputValue();
    assert.match(combined, /Source results/); assert.match(combined, /Target conclusion/);
    await editor().getByRole("checkbox", {name:/Continuous LaTeX preview/}).uncheck();
    await editor().getByLabel("Paper source", {exact:true}).fill(combined.replace("Introduction.", "\\UndefinedRepairCommand"));
    await editor().getByRole("button", {name:"Save merged paper",exact:true}).click();
    await editor().waitFor({state:"hidden"});
    await dialog().getByRole("button", {name:"Validate for review",exact:true}).click();
    await dialog().locator(".staging-validation-error").getByText("Validation failed", {exact:true}).waitFor();
    assert.match(await dialog().locator(".staging-validation-error").innerText(), /Undefined control sequence/);
    assert.equal((await head("repair/target")).id, row.target_commit);
    await page.setViewportSize({width:420,height:900});
    await dialog().getByRole("button", {name:"Edit merged paper",exact:true}).click();
    assert.match(await editor().getByLabel("Paper source", {exact:true}).inputValue(), /UndefinedRepairCommand/);
    const fixed = combined.replace("Introduction.", "Corrected introduction.");
    await editor().getByLabel("Paper source", {exact:true}).fill(fixed);
    await editor().getByRole("button", {name:"Compile preview",exact:true}).click();
    await until(async () => await editor().locator("canvas").count() > 0);
    assert.equal(await editor().locator(".banner.error").count(), 0);
    await page.screenshot({path:resolve(output,"merge-paper-repair-mobile.png"),fullPage:true});
    await editor().getByRole("button", {name:"Save merged paper",exact:true}).click();
    await editor().waitFor({state:"hidden"});
    await dialog().getByRole("button", {name:"Validate for review",exact:true}).click();
    await dialog().getByRole("status").filter({hasText:"Validation passed — ready to merge"}).waitFor();
    await dialog().getByLabel("Commit message", {exact:true}).fill("Reviewed corrected combined manuscript");
    await dialog().getByRole("checkbox", {name:/I reviewed revision/}).check();
    await dialog().getByRole("button", {name:"Approve and merge",exact:true}).click();
    await dialog().getByText(/Published in commit/).waitFor();
    const merged = await head("repair/target");
    assert.equal(merged.state.manuscript.source.body, fixed);
    assert.deepEqual(merged.parents, [row.target_commit, row.merge_source_commit]);
    await page.setViewportSize({width:1440,height:1050});
  });
  assert.deepEqual(errors, []);
  console.log(`${count} merge browser workflows passed`);
} catch (error) {
  writeFileSync(resolve(output, "merge-browser.log"), log);
  if (page) await page.screenshot({path: resolve(output, "merge-browser-failure.png"), fullPage: true}).catch(() => {});
  throw error;
} finally {
  if (browser) await browser.close();
  if (server) {
    server.kill("SIGTERM");
    await new Promise(resolve => server.once("exit", resolve));
  }
  rmSync(runtime, {recursive: true, force: true});
}
