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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-staging-browser-"));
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
  const agent = await api(context, "agents/", "POST", {
    name: "Staging Test Agent",
    paper_ids: [pid],
  });
  function connector(mode = "review") {
    try {
      return JSON.parse(
        execFileSync(
          resolve(app, ".runtime/mcp-venv/bin/python"),
          [resolve(app, "mcp_protocol_check.py")],
          {
            cwd: app,
            env: {
              ...env,
              PAPER_API_URL: base,
              PAPER_API_TOKEN: agent.token,
              PAPER_TEST_PAPER: pid,
              PAPER_TEST_MODE: mode,
            },
            encoding: "utf8",
            stdio: ["ignore", "pipe", "pipe"],
            timeout: 120000,
          },
        ),
      );
    } catch (error) {
      writeFileSync(
        resolve(output, "staging-mcp-failure.log"),
        String(error.stderr || error.message),
      );
      throw new Error(
        "MCP integration failed; see test-results/staging-mcp-failure.log",
      );
    }
  }
  let proposal;
  const draftURL = () => path + "staging/" + proposal.id + "/";
  const dialog = () =>
    page.getByRole("dialog", { name: "Staging workspace", exact: true });
  await check(
    "opening Staging recovers a stalled list without locking the creation form",
    async () => {
      await page.goto(base);
      let calls = 0,
        release;
      const paused = new Promise((resolve) => {
        release = resolve;
      });
      const target = base + "/api/staging/?mine=1&closed=0&kind=content";
      await page.route(target, async (route) => {
        if (++calls !== 1) return route.continue();
        await paused;
        await route
          .fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({ items: [] }),
          })
          .catch(() => {});
      });
      try {
        await page
          .getByRole("button", { name: "Tools · Agent staging", exact: true })
          .click();
        await dialog().getByText("Loading drafts…", { exact: true }).waitFor();
        assert.equal(
          await dialog()
            .getByRole("button", { name: "Close staging", exact: true })
            .isEnabled(),
          true,
        );
        assert.equal(
          await dialog()
            .getByRole("button", { name: "New draft", exact: true })
            .isEnabled(),
          true,
        );
        await until(() => calls === 1);
        await dialog()
          .getByText("Loading drafts…", { exact: true })
          .waitFor({ state: "hidden", timeout: 25000 });
        await dialog()
          .getByText("Loading is taking longer than usual. Retrying…", {
            exact: true,
          })
          .waitFor({ state: "hidden", timeout: 25000 });
        assert.equal(calls, 2);
        assert.equal(await dialog().locator(".banner.error").count(), 0);
        await dialog()
          .getByRole("button", { name: "Close staging", exact: true })
          .click();
      } finally {
        release();
        await page.unroute(target);
      }
    },
  );
  await check(
    "a pending staging list can be closed and reopened without stale responses",
    async () => {
      let calls = 0,
        release;
      const paused = new Promise((resolve) => {
        release = resolve;
      });
      const target = base + "/api/staging/?mine=1&closed=0&kind=content";
      await page.route(target, async (route) => {
        if (++calls !== 1) return route.continue();
        await paused;
        await route.abort().catch(() => {});
      });
      try {
        await page
          .getByRole("button", { name: "Tools · Agent staging", exact: true })
          .click();
        await until(() => calls === 1);
        await dialog()
          .getByRole("button", { name: "Close staging", exact: true })
          .click();
        await page
          .getByRole("button", { name: "Tools · Agent staging", exact: true })
          .click();
        await until(() => calls === 2);
        await dialog()
          .getByText("Loading drafts…", { exact: true })
          .waitFor({ state: "hidden" });
        assert.equal(await dialog().locator(".banner.error").count(), 0);
        await dialog()
          .getByRole("button", { name: "Close staging", exact: true })
          .click();
      } finally {
        release();
        await page.unroute(target);
      }
    },
  );
  await check(
    "list failures offer a safe loading retry and do not claim the list is empty",
    async () => {
      let calls = 0;
      const target = base + "/api/staging/?mine=1&closed=0&kind=content";
      await page.route(target, (route) =>
        ++calls <= 2
          ? route.fulfill({
              status: 503,
              contentType: "application/json",
              body: JSON.stringify({ detail: "Temporary list failure" }),
            })
          : route.continue(),
      );
      try {
        await page
          .getByRole("button", { name: "Tools · Agent staging", exact: true })
          .click();
        await dialog()
          .getByRole("alert")
          .filter({ hasText: /draft list could not be loaded after retrying/ })
          .waitFor();
        assert.equal(calls, 2);
        assert.equal(
          await dialog()
            .getByText("No drafts in this view.", { exact: true })
            .count(),
          0,
        );
        assert.equal(
          await dialog()
            .getByRole("button", { name: "New draft", exact: true })
            .isEnabled(),
          true,
        );
        await dialog()
          .getByRole("button", { name: "Retry loading", exact: true })
          .click();
        await until(() => calls === 3);
        await dialog()
          .getByText("Loading drafts…", { exact: true })
          .waitFor({ state: "hidden" });
        await dialog().getByRole("alert").waitFor({ state: "hidden" });
        assert.equal(await dialog().getByRole("alert").count(), 0);
        await dialog()
          .getByRole("button", { name: "Close staging", exact: true })
          .click();
      } finally {
        await page.unroute(target);
      }
    },
  );
  await check(
    "creating a proposal succeeds while the unrelated list request is stalled",
    async () => {
      let release;
      const paused = new Promise((resolve) => {
        release = resolve;
      });
      const target = base + "/api/staging/?mine=1&closed=0&kind=content";
      await page.route(target, async (route) => {
        await paused;
        await route
          .fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({ items: [] }),
          })
          .catch(() => {});
      });
      try {
        await page
          .getByRole("button", { name: "Tools · Agent staging", exact: true })
          .click();
        await dialog().getByText("Loading drafts…", { exact: true }).waitFor();
        await dialog()
          .getByLabel("Draft title", { exact: true })
          .fill("Create during slow list");
        await dialog()
          .getByRole("button", { name: "New draft", exact: true })
          .click();
        await dialog()
          .getByRole("heading", {
            name: "Create during slow list",
            exact: true,
          })
          .waitFor();
        release();
        await dialog()
          .getByRole("button", { name: "Edit staged paper", exact: true })
          .waitFor();
        assert.equal(await dialog().getByRole("alert").count(), 0);
        await dialog()
          .getByRole("button", { name: "Close staging", exact: true })
          .click();
      } finally {
        release();
        await page.unroute(target);
      }
    },
  );
  await check(
    "non-root human creates a proposal using an owned branch from the toolbar",
    async () => {
      await page.goto(base);
      await page
        .getByRole("button", { name: "Tools · Agent staging", exact: true })
        .click();
      await dialog()
        .getByLabel("Draft title", { exact: true })
        .fill("Human unpublished controls");
      const selected = await dialog()
        .getByLabel("Branch", { exact: true })
        .inputValue();
      assert.notEqual(selected, "master");
      const head = (
        await api(context, path + "?branch=" + encodeURIComponent(selected))
      ).id;
      await dialog()
        .getByRole("button", { name: "New draft", exact: true })
        .click();
      await dialog()
        .getByRole("heading", {
          name: "Human unpublished controls",
          exact: true,
        })
        .waitFor();
      assert.equal(
        (await api(context, path + "?branch=" + encodeURIComponent(selected)))
          .id,
        head,
      );
      await dialog()
        .getByRole("button", { name: "Close staging", exact: true })
        .click();
    },
  );
  await check(
    "draft starts with changes only, previews existing content and resumes saved edits before one commit",
    async () => {
      const baseline = await api(context, path + "?branch=demo/charts");
      const draft = await api(context, path + "staging/", "POST", {
        title: "Focused draft workflow",
        branch: "demo/charts",
        expected_head: baseline.id,
        review_first: true,
      });
      const existing = Object.values(draft.state.experiments).find(
        (item) => !item.deleted,
      );
      const count = Object.values(draft.state.experiments).filter(
        (item) => !item.deleted,
      ).length;
      await page.goto(base + draft.review_url);
      await dialog()
        .getByText(
          "No changes in this draft yet. Add an experiment or edit existing content to begin.",
          { exact: true },
        )
        .waitFor();
      assert.equal(await dialog().locator(".experiment.card").count(), 0);
      assert.equal(
        await dialog()
          .getByRole("button", { name: "Compile proposed paper", exact: true })
          .count(),
        0,
      );
      await dialog()
        .getByRole("button", { name: "Full workspace preview", exact: true })
        .click();
      await dialog()
        .getByRole("heading", { name: existing.title, exact: true })
        .waitFor();
      assert.equal(await dialog().locator(".experiment.card").count(), count);
      await dialog()
        .getByRole("button", { name: "Compile proposed paper", exact: true })
        .waitFor();
      await page.setViewportSize({ width: 420, height: 900 });
      assert.ok(
        await dialog().evaluate((el) => el.scrollWidth <= el.clientWidth + 2),
      );
      await page.screenshot({
        path: resolve(output, "draft-full-preview-mobile.png"),
        fullPage: true,
      });
      await page.setViewportSize({ width: 1440, height: 1050 });
      await dialog()
        .getByRole("button", { name: "Changes in this draft", exact: true })
        .click();
      assert.equal(await dialog().locator(".experiment.card").count(), 0);
      await dialog()
        .getByRole("button", { name: "Edit existing experiment", exact: true })
        .click();
      await dialog()
        .getByLabel("Existing experiment", { exact: true })
        .selectOption(existing.id);
      await dialog()
        .getByRole("button", { name: "Edit selected experiment", exact: true })
        .click();
      await dialog()
        .getByLabel("Title", { exact: true })
        .fill("Reviewed existing experiment");
      // Hold cleanup of the previous editor while the human opens the next one.
      const cleanupPath = "**/api/papers/*/drafts/*/";
      let releaseCleanup, markCleanup;
      const cleanupPaused = new Promise((resolve) => {
        releaseCleanup = resolve;
      });
      const cleanupStarted = new Promise((resolve) => {
        markCleanup = resolve;
      });
      await page.route(cleanupPath, async (route) => {
        if (
          route.request().method() === "PATCH" &&
          route.request().postDataJSON()?.closed
        ) {
          markCleanup();
          await cleanupPaused;
        }
        await route.continue();
      });
      try {
        await dialog()
          .getByRole("button", { name: "Save draft", exact: true })
          .click();
        await dialog()
          .getByRole("heading", {
            name: "Reviewed existing experiment",
            exact: true,
          })
          .waitFor();
        await cleanupStarted;
        assert.equal(await dialog().locator(".experiment.card").count(), 1);
        await dialog()
          .getByRole("button", { name: "Add experiment", exact: true })
          .click();
        const title = dialog().getByLabel("Title", { exact: true });
        await title.fill("Draft unassigned experiment");
        const finished = page.waitForResponse(
          (response) =>
            response.request().method() === "PATCH" &&
            response.url().includes("/drafts/") &&
            response.request().postDataJSON()?.closed === true,
        );
        releaseCleanup();
        await (await finished).finished();
        await page.evaluate(
          () =>
            new Promise((resolve) =>
              requestAnimationFrame(() => requestAnimationFrame(resolve)),
            ),
        );
        assert.equal(await title.inputValue(), "Draft unassigned experiment");
      } finally {
        releaseCleanup();
        await page.unroute(cleanupPath);
      }
      await dialog()
        .getByLabel("Research question or narrative evidence", { exact: true })
        .fill("Illustrative draft creation test.");
      await dialog()
        .getByRole("button", { name: "Save draft", exact: true })
        .click();
      await dialog()
        .getByRole("heading", {
          name: "Draft unassigned experiment",
          exact: true,
        })
        .waitFor();
      assert.equal(
        (await api(context, path + "?branch=demo/charts")).id,
        baseline.id,
      );
      await dialog()
        .getByRole("button", { name: "Close staging", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Tools · Agent staging", exact: true })
        .click();
      const card = dialog()
        .locator("article.staging-item")
        .filter({ hasText: "Focused draft workflow" });
      await card
        .getByRole("button", { name: "Open draft", exact: true })
        .click();
      await dialog()
        .getByRole("heading", {
          name: "Draft unassigned experiment",
          exact: true,
        })
        .waitFor();
      await dialog()
        .getByLabel("Draft revision", { exact: true })
        .selectOption("1");
      await dialog()
        .getByText(
          "No changes in this draft yet. Add an experiment or edit existing content to begin.",
          { exact: true },
        )
        .waitFor();
      assert.equal(await dialog().locator(".experiment.card").count(), 0);
      await dialog()
        .getByLabel("Draft revision", { exact: true })
        .selectOption("latest");
      await dialog()
        .getByRole("heading", {
          name: "Draft unassigned experiment",
          exact: true,
        })
        .waitFor();
      await page.screenshot({
        path: resolve(output, "draft-changes-desktop.png"),
        fullPage: true,
      });
      await dialog()
        .getByRole("button", { name: "Validate for review", exact: true })
        .click();
      await dialog()
        .getByRole("status")
        .filter({ hasText: "Validation passed" })
        .waitFor();
      await dialog()
        .getByLabel("Commit message", { exact: true })
        .fill("Reviewed focused draft");
      await dialog()
        .getByRole("checkbox", { name: /I reviewed revision/ })
        .check();
      await dialog()
        .getByRole("button", { name: "Approve and commit", exact: true })
        .click();
      await dialog().waitFor({ state: "hidden" });
      assert.equal(new URL(page.url()).searchParams.has("staging"), false);
      const after = await api(context, path + "?branch=demo/charts");
      assert.equal(after.parent, baseline.id);
      assert.equal(
        Object.keys(after.state.experiments).length,
        Object.keys(baseline.state.experiments).length + 1,
      );
      assert.deepEqual(
        after.state.experiments[existing.id].tab_ids,
        baseline.state.experiments[existing.id].tab_ids,
      );
      for (const [id, item] of Object.entries(baseline.state.experiments)) {
        if (id !== existing.id)
          assert.deepEqual(after.state.experiments[id], item);
      }
      assert.deepEqual(
        Object.values(after.state.experiments).find(
          (item) => item.title === "Draft unassigned experiment",
        ).tab_ids,
        [],
      );
      assert.deepEqual(after.state.tabs, baseline.state.tabs);
      assert.deepEqual(
        after.state.manuscript.source,
        baseline.state.manuscript.source,
      );
    },
  );
  await check(
    "a delayed creation response times out, unlocks the dialog and retries without duplicating the saved proposal",
    async () => {
      await page
        .getByRole("button", { name: "Tools · Agent staging", exact: true })
        .click();
      await dialog()
        .getByLabel("Draft title", { exact: true })
        .fill("Delayed response recovery");
      let accepted, release;
      const paused = new Promise((resolve) => {
        release = resolve;
      });
      const keys = [];
      const target = base + "/api/" + path + "staging/";
      await page.route(target, async (route) => {
        if (route.request().method() !== "POST") return route.continue();
        keys.push(route.request().headers()["idempotency-key"]);
        if (keys.length !== 1) return route.continue();
        const response = await route.fetch();
        accepted = await response.json();
        await paused;
        await route.fulfill({ response }).catch(() => {});
      });
      try {
        await dialog()
          .getByRole("button", { name: "New draft", exact: true })
          .click();
        await until(() => !!accepted);
        await dialog()
          .getByRole("alert")
          .filter({ hasText: /taking too long/ })
          .waitFor({ timeout: 30000 });
        assert.equal(
          await dialog().getByText("Working…", { exact: true }).count(),
          0,
        );
        assert.equal(
          await dialog()
            .getByRole("button", { name: "Close staging", exact: true })
            .isEnabled(),
          true,
        );
        await dialog()
          .getByRole("button", { name: "New draft", exact: true })
          .click();
        await dialog()
          .getByRole("heading", {
            name: "Delayed response recovery",
            exact: true,
          })
          .waitFor();
        assert.equal(
          new URL(page.url()).searchParams.get("staging"),
          accepted.id,
        );
        assert.equal(keys.length, 2);
        assert.equal(keys[0], keys[1]);
        const proposals = await api(context, path + "staging/");
        assert.equal(
          proposals.filter((p) => p.title === "Delayed response recovery")
            .length,
          1,
        );
        await dialog()
          .getByRole("button", { name: "Close staging", exact: true })
          .click();
      } finally {
        release();
        await page.unroute(target);
      }
    },
  );
  await check(
    "authenticated MCP stages one complete package and cannot self-publish",
    async () => {
      proposal = connector();
      assert.equal(proposal.status, "ready");
      assert.ok(proposal.protocol_calls >= 8);
      assert.equal(
        (await api(context, path + "?branch=demo/charts")).id,
        proposal.base_commit,
      );
    },
  );
  await check(
    "review link loads experiments, protected figures, source diff and revisions",
    async () => {
      await page.goto(base + proposal.review_url);
      await dialog()
        .getByRole("heading", {
          name: "MCP reviewed experiment package",
          exact: true,
        })
        .waitFor();
      await dialog()
        .getByRole("heading", { name: "MCP staged comparison", exact: true })
        .waitFor();
      await dialog().getByText("manuscript.md", { exact: true }).waitFor();
      assert.ok((await dialog().locator(".chart-figure canvas").count()) >= 2);
      await until(
        async () =>
          await dialog()
            .locator(".chart-figure canvas")
            .evaluateAll(
              (canvases) =>
                canvases.length >= 2 &&
                canvases.every(
                  (canvas) => canvas.width > 0 && canvas.height > 0,
                ),
            ),
      );
      assert.equal(
        await page.getByText(/This conflict link is invalid/).count(),
        0,
      );
      await page.reload();
      await dialog()
        .getByRole("heading", { name: "MCP staged comparison", exact: true })
        .waitFor();
      await page.screenshot({
        path: resolve(output, "staging-review-desktop.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "all participants can leave revision comments without changing the branch",
    async () => {
      const row = await api(context, draftURL());
      await api(root, draftURL() + "comments/", "POST", {
        revision: row.revision,
        body: "Root review of the staged charts",
      });
      await dialog()
        .getByRole("button", { name: "Reload latest", exact: true })
        .click();
      await dialog()
        .getByText("Root review of the staged charts", { exact: true })
        .waitFor();
      await dialog()
        .getByRole("textbox", { name: /Comment on revision/ })
        .fill("Alice checked the reproduction inputs");
      await dialog()
        .getByRole("button", { name: "Add review comment", exact: true })
        .click();
      await dialog()
        .getByText("Alice checked the reproduction inputs", { exact: true })
        .waitFor();
      assert.equal(
        (await api(context, path + "?branch=demo/charts")).id,
        proposal.base_commit,
      );
    },
  );
  await check(
    "human can add a staged section and experiment without a content commit",
    async () => {
      await dialog()
        .getByRole("button", { name: "Add section", exact: true })
        .click();
      await dialog()
        .getByLabel("Section title", { exact: true })
        .fill("Human control results");
      await dialog()
        .getByRole("button", { name: "Save section", exact: true })
        .click();
      await dialog()
        .getByRole("button", { name: "Add experiment", exact: true })
        .click();
      await dialog()
        .getByLabel("Title", { exact: true })
        .fill("Human control experiment");
      await dialog()
        .getByLabel("Research question or narrative evidence", { exact: true })
        .fill("Synthetic control for the staged comparison.");
      await dialog()
        .getByRole("checkbox", { name: "Human control results", exact: true })
        .check();
      await dialog()
        .getByRole("button", { name: "Save draft", exact: true })
        .click();
      await dialog()
        .getByRole("heading", { name: "Human control experiment", exact: true })
        .waitFor();
      const row = await api(context, draftURL());
      const section = Object.values(row.state.tabs).find(
        (s) => s.title === "Human control results",
      );
      const experiment = Object.values(row.state.experiments).find(
        (e) => e.title === "Human control experiment",
      );
      assert.ok(experiment.tab_ids.includes(section.id));
      assert.equal(
        (await api(context, path + "?branch=demo/charts")).id,
        proposal.base_commit,
      );
    },
  );
  await check(
    "human paper edits invalidate readiness and permit correction after compile failure",
    async () => {
      await dialog()
        .getByRole("button", { name: "Edit staged paper", exact: true })
        .click();
      await dialog()
        .getByLabel("Source format", { exact: true })
        .selectOption("latex");
      await dialog().getByLabel("Paper source", { exact: true })
        .fill(String.raw`\documentclass{article}
\begin{document}
\UnknownStagedCommand
\end{document}`);
      await dialog()
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await dialog()
        .getByText(/Undefined control sequence/)
        .waitFor();
      await dialog().getByLabel("Paper source", { exact: true })
        .fill(String.raw`\documentclass{article}
\title{\papertitle}
\begin{document}
\maketitle
\section{Results}
Synthetic example reviewed by the human owner.
\end{document}`);
      await dialog()
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await dialog().locator("canvas").last().waitFor();
      await dialog()
        .getByRole("button", { name: "Save staged paper", exact: true })
        .click();
      await dialog()
        .getByRole("button", { name: "Edit staged paper", exact: true })
        .waitFor();
      assert.equal((await api(context, draftURL())).status, "draft");
      assert.equal(
        await dialog()
          .getByRole("button", { name: "Approve and commit", exact: true })
          .isDisabled(),
        true,
      );
    },
  );
  await check(
    "staging preview compiles and review publishes exactly one content commit",
    async () => {
      // Both PDFs must appear without clicking Compile proposed paper.
      await until(
        async () =>
          (await dialog().locator(".paper-comparison canvas").count()) >= 2,
      );
      await dialog()
        .getByRole("heading", { name: /Proposed paper · revision/ })
        .waitFor();
      assert.ok(
        (await dialog().locator("details[open] .staging-diff").count()) > 0,
      );
      await dialog()
        .getByRole("button", { name: "Validate for review", exact: true })
        .click();
      await until(
        async () => (await api(context, draftURL())).status === "ready",
      );
      await dialog()
        .getByRole("textbox", { name: "Commit message", exact: true })
        .fill("Approve paper and synthetic experiments together");
      await dialog()
        .getByRole("checkbox", { name: /I reviewed revision/ })
        .check();
      await dialog()
        .getByRole("button", { name: "Approve and commit", exact: true })
        .click();
      await dialog().waitFor({ state: "hidden" });
      assert.equal(new URL(page.url()).searchParams.has("staging"), false);
      const head = await api(context, path + "?branch=demo/charts");
      assert.equal(head.parent, proposal.base_commit);
      assert.equal(head.state.manuscript.source.format, "latex");
      assert.ok(
        Object.values(head.state.experiments).some(
          (e) => e.title === "MCP staged comparison",
        ),
      );
      assert.ok(
        Object.values(head.state.tabs).some((s) => s.title === "MCP Results"),
      );
      assert.equal(new URL(page.url()).searchParams.has("staging"), false);
    },
  );
  await check(
    "agent permissions persist and mandatory review overrides a direct request",
    async () => {
      await page
        .getByRole("button", {
          name: "Account & agents · Preferences",
          exact: true,
        })
        .click();
      const agentRow = page
        .locator(".agent-row")
        .filter({ hasText: "Staging Test Agent" });
      await agentRow
        .getByRole("button", { name: "Permissions", exact: true })
        .click();
      await agentRow
        .getByRole("checkbox", {
          name: "Allow this agent to commit without human approval",
          exact: true,
        })
        .uncheck();
      await agentRow
        .getByRole("button", { name: "Save permissions", exact: true })
        .click();
      await until(
        async () =>
          (await api(context, `agents/${agent.id}/permissions/`)).permissions
            .publish === "approval",
      );
      const required = connector("required");
      assert.equal(required.status, "draft");
      await api(context, `agents/${agent.id}/permissions/`, "PATCH", {
        permissions: { publish: "allowed" },
      });
      const direct = connector("direct");
      assert.equal(direct.status, "published");
      await page
        .getByRole("dialog", { name: "Account & agents", exact: true })
        .getByRole("button", { name: "Close", exact: true })
        .click();
    },
  );
  await check(
    "administrative approval can be reviewed once without exposing credentials",
    async () => {
      await api(context, `agents/${agent.id}/permissions/`, "PATCH", {
        permissions: { account: "approval" },
      });
      const key = crypto.randomUUID(),
        body = { showPaperComments: false };
      const headers = {
        Authorization: `Bearer ${agent.token}`,
        "Idempotency-Key": key,
      };
      const waiting = await context.request.patch(
        base + "/api/account/preferences/",
        { headers, data: body },
      );
      assert.equal(waiting.status(), 403);
      const item = await waiting.json();
      await page.goto(base + item.approval_url);
      const review = page.getByRole("dialog", {
        name: "Agent action approvals",
        exact: true,
      });
      await review
        .getByRole("button", { name: "Approve exact action", exact: true })
        .click();
      await review.getByText("approved", { exact: true }).waitFor();
      const accepted = await context.request.patch(
        base + "/api/account/preferences/",
        {
          headers: { ...headers, "X-Papertrail-Approval": item.approval_id },
          data: body,
        },
      );
      assert.equal(accepted.status(), 200);
      const repeated = await context.request.patch(
        base + "/api/account/preferences/",
        {
          headers: { ...headers, "X-Papertrail-Approval": item.approval_id },
          data: body,
        },
      );
      assert.equal(repeated.status(), 409);
      await review.getByRole("button", { name: "Close", exact: true }).click();
    },
  );
  await check(
    "staging link survives login and mobile dark-mode layout",
    async () => {
      const fresh = await browser.newContext({
          viewport: { width: 420, height: 900 },
        }),
        mobile = await fresh.newPage();
      await mobile.goto(base + proposal.review_url);
      await mobile.getByLabel("Username", { exact: true }).fill("alice");
      await mobile.getByLabel("Password", { exact: true }).fill(fixture.alice);
      await mobile.getByRole("button", { name: /Sign in/ }).click();
      await mobile
        .getByRole("dialog", { name: "Staging workspace", exact: true })
        .getByText(/Published in commit/)
        .waitFor();
      await api(fresh, "account/preferences/", "PATCH", { darkMode: true });
      await mobile.reload();
      await mobile
        .getByRole("dialog", { name: "Staging workspace", exact: true })
        .getByRole("heading", { name: "MCP staged comparison", exact: true })
        .waitFor();
      await until(
        async () =>
          (await mobile
            .getByRole("dialog", { name: "Staging workspace", exact: true })
            .getByText("Status unavailable", { exact: true })
            .count()) === 0,
      );
      assert.equal(
        await mobile.evaluate(() => document.documentElement.dataset.theme),
        "dark",
      );
      await mobile.screenshot({
        path: resolve(output, "staging-review-mobile-dark.png"),
        fullPage: true,
      });
      await fresh.close();
    },
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "staging-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "staging-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "staging-failure.png"),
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
