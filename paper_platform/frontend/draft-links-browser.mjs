import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import {
  mkdtempSync,
  readFileSync,
  writeFileSync,
  mkdirSync,
  rmSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
process.env.PLAYWRIGHT_BROWSERS_PATH ||= resolve(app, ".runtime/browsers");
const { chromium } = await import("playwright");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-draft-links-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_PRODUCTION: "0",
  PAPER_DEMO_LOGIN: "1",
  PAPER_FRONTEND_ROOT: resolve(app, ".runtime/chat-dist"),
};
delete env.PGDATABASE;
let browser,
  server,
  page,
  log = "",
  passed = 0;
const errors = [];
async function until(fn) {
  for (let i = 0; i < 120; i++) {
    if (await fn()) return;
    await new Promise((r) => setTimeout(r, 150));
  }
  throw Error("Timed out");
}
async function check(label, fn) {
  await fn();
  passed++;
  console.log("PASS " + label);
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
  async function api(path, method = "GET", data, status = 200, token = "") {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const r = await context.request.fetch(base + "/api/" + path, {
      method,
      data,
      headers: {
        "X-CSRFToken": csrf,
        "Idempotency-Key": crypto.randomUUID(),
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
    });
    assert.equal(r.status(), status, await r.text());
    return status === 204 ? null : r.json();
  }
  await api("login/", "POST", { username: "root", password: fixture.root });
  const pid = fixture.paper_ids[0],
    prefix = `papers/${pid}/`;
  const before = await api(prefix + "branches/"),
    head = (await api(prefix)).id;
  const drafts = [];
  for (const title of ["Draft A", "Draft B", "Draft C", "Draft D"])
    drafts.push(
      await api(
        prefix + "staging/",
        "POST",
        { title, branch: "master", expected_head: head, review_first: true },
        201,
      ),
    );
  const agent = await api(
    "agents/",
    "POST",
    { name: "Draft link test agent", paper_ids: [pid] },
    201,
  );
  const instance = crypto.randomUUID(),
    service = crypto.randomUUID();
  await api(
    "chat/services/",
    "POST",
    {
      id: service,
      instance,
      provider: "codex",
      label: "Test service",
      machine: "test",
      working_directory: "/tmp/test",
      runtime_ready: true,
    },
    201,
    agent.token,
  );
  const chat = await api(
    prefix + "chat/",
    "POST",
    { service_id: service, branch: "master", title: "Recent draft test" },
    201,
  );
  async function finish() {
    const { job } = await api(
      `chat/services/${service}/claim/`,
      "POST",
      { instance },
      200,
      agent.token,
    );
    assert.ok(job);
    if (job.kind === "initialize")
      await api(
        `chat/jobs/${job.id}/`,
        "POST",
        {
          instance,
          claim: job.claim,
          action: "session",
          event_id: crypto.randomUUID(),
          session_id: crypto.randomUUID(),
        },
        200,
        agent.token,
      );
    await api(
      `chat/jobs/${job.id}/`,
      "POST",
      {
        instance,
        claim: job.claim,
        action: "complete",
        event_id: crypto.randomUUID(),
        body: "Draft ready for review.",
      },
      200,
      agent.token,
    );
  }
  await finish();
  for (const i of [0, 1, 0, 2, 3, 0]) {
    await api(
      prefix + `chat/${chat.id}/messages/`,
      "POST",
      {
        body: "Review " + drafts[i].title,
        context: { proposal_id: drafts[i].id },
      },
      201,
    );
    await finish();
  }
  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  await page.locator("#paper-switch").selectOption(pid);
  await page.getByLabel("Open private agent chat").click();
  const links = page.locator(".chat-recent-drafts a");
  await check(
    "chat shows three distinct numbered drafts, latest first",
    async () => {
      await until(async () => (await links.count()) === 3);
      assert.deepEqual(
        await links.evaluateAll((nodes) =>
          nodes.map((n) => new URL(n.href).searchParams.get("staging")),
        ),
        [drafts[0].id, drafts[3].id, drafts[2].id],
      );
      assert.match(await links.nth(0).innerText(), /1 · Latest — Draft A/);
      assert.match(await links.nth(1).innerText(), /2 — Draft D/);
      assert.match(await links.nth(2).innerText(), /3 — Draft C/);
      await page.screenshot({
        path: resolve(output, "draft-links-desktop.png"),
        fullPage: true,
      });
    },
  );
  await check("recent drafts collapse compactly and remember the choice after reopen and reload", async () => {
    const section = page.getByRole("region", { name: "Recent drafts", exact: true });
    const expandedHeight = (await section.boundingBox()).height;
    await page.getByLabel("Message your agent").fill("Keep my unsent request");
    await page.getByRole("button", { name: "Collapse recent drafts", exact: true }).click();
    await until(async () => (await api(prefix + `chat/${chat.id}/`)).client_state.recent_drafts_collapsed === true);
    assert.equal(await links.first().isVisible(), false);
    assert.ok((await section.boundingBox()).height < expandedHeight / 2);
    await page.getByLabel("Close agent chat").click();
    await page.getByLabel("Open private agent chat").click();
    assert.equal(await page.getByRole("button", { name: "Expand recent drafts", exact: true }).getAttribute("aria-expanded"), "false");
    await page.reload();
    await page.locator("#paper-switch").selectOption(pid);
    await page.getByLabel("Open private agent chat").click();
    await page.getByRole("button", { name: "Expand recent drafts", exact: true }).waitFor();
    assert.equal(await links.first().isVisible(), false);
    assert.equal(await page.getByLabel("Message your agent").inputValue(), "Keep my unsent request");
    await page.setViewportSize({ width: 420, height: 900 });
    await page.screenshot({ path: resolve(output, "chat-drafts-collapsed-mobile.png"), fullPage: true });
    await page.getByRole("button", { name: "Expand recent drafts", exact: true }).click();
    await until(async () => (await api(prefix + `chat/${chat.id}/`)).client_state.recent_drafts_collapsed === false);
    assert.equal(await links.first().isVisible(), true);
    await page.setViewportSize({ width: 1440, height: 1050 });
  });
  await page.getByLabel("Close agent chat").click();
  await page
    .getByRole("button", { name: "Tools · Agent staging", exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "Staging workspace",
    exact: true,
  });
  const card = (title) =>
    dialog
      .locator("article")
      .filter({ has: page.getByRole("heading", { name: title, exact: true }) });
  await check(
    "delete cancellation keeps the draft; confirmed deletion removes its card",
    async () => {
      page.once("dialog", (d) => d.dismiss());
      await card("Draft A")
        .getByRole("button", { name: "Delete draft: Draft A", exact: true })
        .click();
      assert.equal(await card("Draft A").count(), 1);
      page.once("dialog", (d) => d.accept());
      await card("Draft A")
        .getByRole("button", { name: "Delete draft: Draft A", exact: true })
        .click();
      await card("Draft A").waitFor({ state: "hidden" });
      await api(prefix + `staging/${drafts[0].id}/`, "GET", undefined, 404);
      assert.deepEqual(await api(prefix + "branches/"), before);
    },
  );
  await check("a stale card cannot delete newer draft changes", async () => {
    await api(prefix + `staging/${drafts[2].id}/`, "POST", {
      action: "save",
      expected_revision: drafts[2].revision,
      commands: [{ type: "metadata", title: "New draft wording" }],
    });
    page.once("dialog", (d) => d.accept());
    await card("Draft C")
      .getByRole("button", { name: "Delete draft: Draft C", exact: true })
      .click();
    await dialog
      .getByRole("alert")
      .filter({ hasText: "The draft changed" })
      .waitFor();
    assert.equal(await card("Draft C").count(), 1);
    await dialog.getByRole("button", { name: "Reload", exact: true }).click();
  });
  await check(
    "an open draft can be deleted and returns to saved drafts",
    async () => {
      await card("Draft B")
        .getByRole("button", { name: "Open draft", exact: true })
        .click();
      page.once("dialog", (d) => d.accept());
      await dialog
        .getByRole("button", { name: "Delete draft", exact: true })
        .click();
      await dialog
        .getByRole("heading", { name: "Saved drafts", exact: true })
        .waitFor();
      assert.equal(await card("Draft B").count(), 0);
      await dialog
        .getByRole("button", { name: "Close staging", exact: true })
        .click();
    },
  );
  await check(
    "deleted drafts disappear from chat and remaining links renumber on mobile",
    async () => {
      await page.getByLabel("Open private agent chat").click();
      await until(async () => (await links.count()) === 2);
      assert.match(await links.nth(0).innerText(), /1 · Latest — Draft D/);
      assert.match(await links.nth(1).innerText(), /2 — Draft C/);
      await page.setViewportSize({ width: 420, height: 900 });
      assert.ok(
        await page
          .locator(".chat-recent-drafts")
          .evaluate((el) => el.scrollWidth <= el.clientWidth + 2),
      );
      await page.screenshot({
        path: resolve(output, "draft-links-mobile.png"),
        fullPage: true,
      });
      assert.deepEqual(await api(prefix + "branches/"), before);
    },
  );
  assert.deepEqual(errors, []);
  console.log(`${passed} draft-link browser checks passed`);
} catch (error) {
  writeFileSync(resolve(output, "draft-links-browser-server.log"), log);
  if (page)
    await page
      .screenshot({
        path: resolve(output, "draft-links-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
  throw error;
} finally {
  await browser?.close();
  if (server) {
    const exited = new Promise((r) => server.once("exit", r));
    server.kill("SIGTERM");
    await exited;
  }
  rmSync(runtime, { recursive: true, force: true });
}
