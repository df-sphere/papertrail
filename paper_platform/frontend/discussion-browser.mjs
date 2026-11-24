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
import { chromium } from "playwright";
const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-discussion-browser-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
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
  await page.goto(base);
  await page
    .getByRole("heading", {
      name: "Measuring urban canopy cooling",
      exact: true,
    })
    .waitFor();
  const original = await api(context, path);
  let tid;
  await check(
    "Alice comments on master without advancing the content branch",
    async () => {
      await page
        .getByPlaceholder("Share a question, finding, or decision…")
        .fill("Please add error bars — database review");
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .locator(".thread")
        .filter({ hasText: "Please add error bars — database review" })
        .waitFor();
      const view = await api(context, path + "discussions/");
      tid = Object.values(view.threads).find((t) =>
        t.comments[0].body.startsWith("Please add error bars"),
      ).id;
      assert.equal((await api(context, path)).id, original.id);
      assert.equal(view.threads[tid].commit_id, original.id);
    },
  );
  let updated;
  await check(
    "content saves use their original base while open comments remain visible with an anchor",
    async () => {
      updated = await api(root, path + "changes/", "POST", {
        branch: "master",
        expected_head: original.id,
        note: "Update content",
        command: { type: "metadata", title: "Database comment example" },
      });
      assert.equal(updated.parent, original.id);
      assert.deepEqual(updated.state.threads, {});
      await page.getByRole("button", { name: "Refresh workspace" }).click();
      await page
        .getByRole("heading", { name: "Database comment example", exact: true })
        .waitFor();
      const thread = page.locator(`[data-thread-id="${tid}"]`);
      await thread
        .getByText("Please add error bars — database review", { exact: true })
        .waitFor();
      assert.ok(
        (
          await thread
            .getByRole("button", { name: /Originally posted/ })
            .innerText()
        ).includes(original.id.slice(0, 8)),
      );
      await page.getByLabel("This commit only", { exact: true }).check();
      assert.equal(await page.locator(`[data-thread-id="${tid}"]`).count(), 0);
      await page.getByLabel("This commit only", { exact: true }).uncheck();
      await thread.waitFor();
    },
  );
  await check(
    "historical revisions accept comments without changing content",
    async () => {
      await page
        .locator(`[data-thread-id="${tid}"]`)
        .getByRole("button", { name: /Originally posted/ })
        .click();
      await page
        .locator(".banner")
        .filter({
          hasText:
            "Viewing historical paper content. You can comment on this revision.",
        })
        .waitFor();
      await page
        .getByPlaceholder("Share a question, finding, or decision…")
        .fill("Reviewing the original revision");
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .getByText("Reviewing the original revision", { exact: true })
        .waitFor();
      assert.equal((await api(context, path)).id, updated.id);
      await page.getByRole("button", { name: "Return to current" }).click();
      await page
        .getByRole("heading", { name: "Database comment example", exact: true })
        .waitFor();
    },
  );
  await check(
    "resolved paper comments hide by default and expand individually when enabled",
    async () => {
      const thread = page.locator(`[data-thread-id="${tid}"]`);
      await thread
        .getByRole("button", { name: "Resolve", exact: true })
        .click();
      await thread.waitFor({ state: "detached" });
      await page.getByLabel("Show resolved comments", { exact: true }).check();
      await thread.waitFor();
      assert.equal(await thread.locator(".comment").count(), 0);
      assert.equal(await thread.locator(".author strong").innerText(), "alice");
      assert.match(
        await thread.locator(".comment-recipient").innerText(),
        /General/,
      );
      await thread
        .getByRole("button", { name: "Expand resolved discussion" })
        .click();
      assert.equal(await thread.locator(".comment").count(), 1);
      await thread
        .getByRole("button", { name: "Collapse resolved discussion" })
        .click();
      assert.equal(await thread.locator(".comment").count(), 0);
      await page.reload();
      await thread.waitFor();
      assert.equal(await thread.locator(".comment").count(), 0);
      assert.equal(
        (await api(context, "account/preferences/")).showResolvedPaperComments,
        true,
      );
    },
  );
  await check(
    "paper page and Preferences share the resolved-comment setting",
    async () => {
      await page.getByRole("button", { name: /Account & agents/ }).click();
      const menu = page.getByRole("dialog", {
        name: "Account & agents",
        exact: true,
      });
      assert.equal(
        await menu
          .getByLabel("Show resolved paper comments", { exact: true })
          .isChecked(),
        true,
      );
      await menu
        .getByLabel("Show resolved paper comments", { exact: true })
        .uncheck();
      await until(
        async () =>
          !(await api(context, "account/preferences/"))
            .showResolvedPaperComments,
      );
      await page.getByRole("button", { name: "Close", exact: true }).click();
      assert.equal(await page.locator(`[data-thread-id="${tid}"]`).count(), 0);
      await page.getByLabel("Show resolved comments", { exact: true }).check();
    },
  );
  let experimentId, experimentThread;
  await check(
    "experiment comments use independent resolved visibility and remain collapsed",
    async () => {
      const head = await api(root, path);
      const saved = await api(root, path + "changes/", "POST", {
        branch: "master",
        expected_head: head.id,
        note: "Create experiment",
        command: {
          type: "experiment",
          title: "Discussion experiment",
          question: "Do comments stay independent?",
        },
      });
      experimentId = Object.values(saved.state.experiments).find(
        (e) => e.title === "Discussion experiment",
      ).id;
      const result = await api(context, path + "discussions/", "POST", {
        branch: "master",
        commit_id: saved.id,
        command: {
          type: "comment",
          target: { kind: "experiment", id: experimentId },
          body: "Resolved experiment question",
        },
      });
      experimentThread = result.event.thread.id;
      await api(context, path + "discussions/", "POST", {
        branch: "master",
        commit_id: saved.id,
        command: { type: "resolve", id: experimentThread, resolved: true },
      });
      await page.getByRole("button", { name: "Refresh workspace" }).click();
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      await page
        .getByLabel("Show experiment comments", { exact: true })
        .check();
      assert.equal(
        await page
          .getByLabel("Show resolved comments", { exact: true })
          .isChecked(),
        false,
      );
      assert.equal(
        await page.locator(`[data-thread-id="${experimentThread}"]`).count(),
        0,
      );
      await page.getByLabel("Show resolved comments", { exact: true }).check();
      const thread = page.locator(`[data-thread-id="${experimentThread}"]`);
      await thread.waitFor();
      assert.equal(await thread.locator(".comment").count(), 0);
      await thread
        .getByRole("button", { name: "Expand resolved discussion" })
        .click();
      await thread.getByRole("button", { name: "Reopen", exact: true }).click();
      await page
        .getByLabel("Show resolved comments", { exact: true })
        .uncheck();
      await thread
        .getByRole("button", { name: "Resolve", exact: true })
        .waitFor();
      assert.equal(
        (await api(context, "account/preferences/")).showResolvedPaperComments,
        true,
      );
    },
  );
  await check(
    "experiment page and Preferences synchronize resolved visibility in both directions",
    async () => {
      await page.getByRole("button", { name: /Account & agents/ }).click();
      const menu = page.getByRole("dialog", {
        name: "Account & agents",
        exact: true,
      });
      assert.equal(
        await menu
          .getByLabel("Show resolved experiment comments", { exact: true })
          .isChecked(),
        false,
      );
      await menu
        .getByLabel("Show resolved experiment comments", { exact: true })
        .check();
      await until(
        async () =>
          (await api(context, "account/preferences/"))
            .showResolvedExperimentComments,
      );
      await page.getByRole("button", { name: "Close", exact: true }).click();
      assert.equal(
        await page
          .getByLabel("Show resolved comments", { exact: true })
          .isChecked(),
        true,
      );
    },
  );
  await check(
    "comments refresh across browsers while content heads remain unchanged",
    async () => {
      const head = await api(context, path);
      await api(root, path + "discussions/", "POST", {
        branch: "master",
        commit_id: head.id,
        command: {
          type: "comment",
          target: { kind: "experiment", id: experimentId },
          body: "Live comment from another browser",
        },
      });
      await page
        .getByText("Live comment from another browser", { exact: true })
        .waitFor();
      assert.equal((await api(context, path)).id, head.id);
    },
  );
  await check(
    "resolved preferences follow Alice into a new browser and stay isolated from another user",
    async () => {
      const fresh = await browser.newContext();
      await login(fresh, "alice");
      const prefs = await api(fresh, "account/preferences/");
      assert.equal(prefs.showResolvedPaperComments, true);
      assert.equal(prefs.showResolvedExperimentComments, true);
      const other = await browser.newContext();
      await login(other, "professor");
      const theirs = await api(other, "account/preferences/");
      assert.equal(theirs.showResolvedPaperComments, false);
      assert.equal(theirs.showResolvedExperimentComments, false);
      await fresh.close();
      await other.close();
    },
  );
  await check(
    "resolved controls and compact comments fit mobile and dark mode",
    async () => {
      await api(context, "account/preferences/", "PATCH", { darkMode: true });
      await page.reload();
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      await page.setViewportSize({ width: 390, height: 844 });
      const currentThread = (await api(context, path + "discussions/")).threads[
        experimentThread
      ];
      await api(context, path + "discussions/", "POST", {
        branch: "master",
        commit_id: (await api(context, path)).id,
        command: {
          type: "resolve",
          id: experimentThread,
          resolved: true,
          expected_version: currentThread.version,
        },
      });
      await page
        .locator(`[data-thread-id="${experimentThread}"]`)
        .getByRole("button", { name: "Expand resolved discussion" })
        .waitFor();
      await page
        .getByLabel("Show resolved comments", { exact: true })
        .waitFor();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "discussion-mobile-dark.png"),
        fullPage: true,
      });
    },
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "discussions-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "discussions-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "discussions-failure.png"),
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
