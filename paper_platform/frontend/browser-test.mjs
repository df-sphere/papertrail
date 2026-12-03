import { chromium } from "playwright";
import { execFileSync, spawn } from "node:child_process";
import {
  readFileSync,
  mkdtempSync,
  mkdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
import assert from "node:assert/strict";
import { sectionBrowserChecks } from "./section-browser.mjs";
import { evidenceBrowserChecks } from "./evidence-browser.mjs";
import { ownershipBrowserChecks } from "./ownership-browser.mjs";
import { themeBrowserChecks } from "./theme-browser.mjs";
import { preferenceBrowserChecks } from "./preference-browser.mjs";

const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-browser-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_PRODUCTION: "0",
  PAPER_DEMO_LOGIN: "1",
};
delete env.PGDATABASE;
const python = resolve(app, ".venv/bin/python");
execFileSync(python, ["manage.py", "migrate", "--noinput"], {
  cwd: app,
  env,
  stdio: "pipe",
});
execFileSync(python, ["manage.py", "seed_demo"], {
  cwd: app,
  env,
  stdio: "pipe",
});
const credentials = JSON.parse(
  readFileSync(resolve(runtime, "demo-access.json"), "utf8"),
);
const probe = createServer();
await new Promise((r) => probe.listen(0, "127.0.0.1", r));
const port = probe.address().port;
await new Promise((r) => probe.close(r));
const base = `http://127.0.0.1:${port}`;
const server = spawn(
  python,
  ["manage.py", "runserver", `127.0.0.1:${port}`, "--noreload"],
  { cwd: app, env, stdio: ["ignore", "pipe", "pipe"] },
);
let serverLog = "";
server.stdout.on("data", (d) => (serverLog += d));
server.stderr.on("data", (d) => (serverLog += d));
let browser;
const errors = [];
let count = 0;
async function check(label, fn) {
  await fn();
  count++;
  process.stdout.write(`PASS ${label}\n`);
}
try {
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(base + "/api/session/")).ok) break;
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
    if (i === 99) throw Error("Server did not start");
  }
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1500, height: 1100 },
  });
  const page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  await check("login and rendered manuscript", async () => {
    await page.getByLabel("Username", { exact: true }).waitFor();
    assert.equal(
      await page.getByLabel("Username", { exact: true }).inputValue(),
      "alice",
    );
    assert.equal(
      await page.getByLabel("Password", { exact: true }).inputValue(),
      credentials.alice,
    );
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page
      .getByRole("heading", {
        name: "Measuring urban canopy cooling",
        exact: true,
      })
      .waitFor();
    await page.waitForFunction(
      () => document.querySelector("canvas")?.width > 500,
    );
    assert.equal(await page.getByRole("navigation").count(), 1);
  });
  const pid = credentials.paper_ids[0],
    token = credentials.agents.ResearchAgent;
  const workingBranch = "draft/browser-review";
  let apiBranch = workingBranch;
  async function api(path, method = "GET", body, key) {
    if (path === `papers/${pid}/`)
      path += `?branch=${encodeURIComponent(apiBranch)}`;
    if (path === `papers/${pid}/changes/` && body && !body.branch)
      body = { ...body, branch: apiBranch };
    const r = await fetch(base + "/api/" + path, {
      method,
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await r.json();
    assert.ok(r.ok, JSON.stringify(data));
    return data;
  }
  const rootContext = await browser.newContext({
    viewport: { width: 1500, height: 1100 },
  });
  let rootCsrf = (
    await (await rootContext.request.get(base + "/api/session/")).json()
  ).csrf;
  const rootLogin = await rootContext.request.post(base + "/api/login/", {
    headers: { "X-CSRFToken": rootCsrf },
    data: { username: "root", password: credentials.root },
  });
  assert.equal(rootLogin.status(), 200);
  rootCsrf = (
    await (await rootContext.request.get(base + "/api/session/")).json()
  ).csrf;
  async function rootApi(path, method = "GET", data) {
    const r = await rootContext.request.fetch(base + "/api/" + path, {
      method,
      data,
      headers: {
        "X-CSRFToken": rootCsrf,
        "Idempotency-Key": crypto.randomUUID(),
      },
    });
    const value = await r.json();
    assert.ok(r.ok(), JSON.stringify(value));
    return value;
  }
  async function humanApi(path, method = "GET", data) {
    if (path === `papers/${pid}/`)
      path += `?branch=${encodeURIComponent(apiBranch)}`;
    if (path === `papers/${pid}/changes/` && data && !data.branch)
      data = { ...data, branch: apiBranch };
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await context.request.fetch(base + "/api/" + path, {
      method,
      data,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": crypto.randomUUID() },
    });
    const result = await response.json();
    assert.ok(response.ok(), JSON.stringify(result));
    return result;
  }
  async function forkUI(name) {
    await page
      .getByRole("button", { name: "Branch from this revision", exact: true })
      .click();
    await page.getByLabel("New branch name").fill(name);
    await page
      .getByLabel("Branch purpose")
      .fill("Prepare independent edits for root review");
    await page.getByRole("button", { name: "Save to workspace" }).click();
    await page.waitForFunction(
      (name) =>
        document.querySelector('select[aria-label="Workspace branch"]')
          ?.value === name,
      name,
    );
    await page
      .getByRole("button", { name: "Edit details", exact: true })
      .waitFor();
  }
  await check(
    "master permits Alice comments while working branches enable content edits",
    async () => {
      assert.equal(
        await page
          .getByRole("button", { name: "Post comment", exact: true })
          .count(),
        1,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "Edit details", exact: true })
          .count(),
        0,
      );
      await forkUI(workingBranch);
    },
  );
  async function agentComment(body) {
    const head = await api(`papers/${pid}/`);
    return api(
      `papers/${pid}/changes/`,
      "POST",
      {
        expected_head: head.id,
        note: "Browser integration: agent comment",
        command: { type: "comment", body },
      },
      crypto.randomUUID(),
    );
  }
  await check("human comment visible through the agent API", async () => {
    await page.getByLabel("Add a review note").fill("Browser human note");
    await page
      .getByRole("button", { name: "Post comment", exact: true })
      .click();
    await page
      .locator(".comment")
      .getByText("Browser human note", { exact: true })
      .waitFor();
    const r = await api(`papers/${pid}/`);
    assert.ok(
      Object.values((await api(`papers/${pid}/discussions/?branch=${encodeURIComponent(apiBranch)}`)).threads).some((t) =>
        t.comments.some(
          (c) =>
            c.body === "Browser human note" && c.actor.username === "alice",
        ),
      ),
    );
  });
  await check("agent comments visible in the human interface", async () => {
    await agentComment("Browser agent note");
    await page.getByRole("button", { name: "Refresh workspace" }).click();
    await page
      .locator(".comment")
      .getByText("Browser agent note", { exact: true })
      .waitFor();
    await page
      .getByText("ResearchAgent (alice)", { exact: true })
      .first()
      .waitFor();
  });
  await check(
    "concurrent comments append once without refresh or rebasing",
    async () => {
      await page.getByLabel("Add a review note").fill("Keep my stale draft");
      await agentComment("Concurrent agent note");
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .locator(".comment")
        .getByText("Concurrent agent note", { exact: true })
        .waitFor();
      await page
        .locator(".comment")
        .getByText("Keep my stale draft", { exact: true })
        .waitFor();
    },
  );
  await check("PDF search finds extracted text", async () => {
    await page.getByLabel("Search manuscript").fill("sampling");
    await page.getByRole("button", { name: "Find", exact: true }).click();
    await page.getByText("Match on page 1", { exact: true }).waitFor();
  });
  await check("PDF zoom changes visible page size", async () => {
    await page.getByLabel("PDF zoom").fill("150");
      await page.getByLabel("PDF zoom").press("Enter");
    await page.waitForFunction(() => {
      const c = document.querySelector("canvas");
      return c && c.clientWidth > c.parentElement.clientWidth;
    });
    await page.getByLabel("PDF zoom").fill("100");
      await page.getByLabel("PDF zoom").press("Enter");
    await page.waitForFunction(() => {
      const c = document.querySelector("canvas");
      return c && c.clientWidth <= c.parentElement.clientWidth;
    });
  });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: resolve(output, "workspace-desktop.png"),
    fullPage: true,
  });
  await check("experiment table and pending tasks", async () => {
    await page
      .getByRole("button", { name: "Experiments", exact: true })
      .click();
    await page
      .getByRole("heading", { name: "Illustrative shade survey" })
      .waitFor();
    assert.equal(await page.locator(".content tbody tr").count(), 2);
    await page.getByRole("cell", { name: "-2.4 °C", exact: true }).waitFor();
    await page.getByRole("button", { name: /^Pending/ }).click();
    await page
      .getByText("Document the illustrative sampling protocol", { exact: true })
      .waitFor();
    await page.getByRole("combobox", { name: /^Status:/ }).selectOption("done");
    await page.waitForFunction(
      () =>
        document.querySelector('select[aria-label^="Status:"]')?.value ===
        "done",
    );
  });
  await check("historical content stays unchanged and accepts anchored comments", async () => {
    const first = (await api(`papers/${pid}/history/`)).items[0];
    await page
      .getByRole("combobox", { name: "Workspace revision" })
      .selectOption(first.id);
    await page.getByRole("button", { name: "Paper", exact: true }).click();
    await page
      .getByRole("heading", { name: "A place for your manuscript" })
      .waitFor();
    assert.equal(
      await page.getByRole("button", { name: "Post comment" }).count(),
      1,
    );
    await page
      .getByRole("button", { name: "Experiments", exact: true })
      .click();
    await page.getByRole("heading", { name: "No experiments yet" }).waitFor();
    await page.getByRole("button", { name: "Return to current" }).click();
    await page
      .getByRole("heading", { name: "Illustrative shade survey" })
      .waitFor();
  });
  await check(
    "unrelated narrative-only paper and root-only onboarding",
    async () => {
      await page
        .getByLabel("Selected paper")
        .selectOption(credentials.paper_ids[1]);
      await page
        .getByRole("heading", { name: "Reading rooms and public memory" })
        .waitFor();
      await page
        .getByRole("heading", { name: "A place for your manuscript" })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Add paper", exact: true })
          .count(),
        0,
      );
      await forkUI("draft/coastal-review");
      await page.getByRole("button", { name: "Edit details" }).click();
      await page
        .getByLabel("Title", { exact: true })
        .fill("Coastal oral histories");
      await page
        .getByLabel("Change note")
        .fill("Clarified the workspace title");
      await page.getByRole("button", { name: "Save to workspace" }).click();
      await page
        .getByRole("heading", { name: "Coastal oral histories" })
        .waitFor();
    },
  );
  await check("versioned manuscript upload through the interface", async () => {
    const source = await api(`papers/${pid}/`);
    const buffer = readFileSync(
      resolve(
        runtime,
        "common/papers",
        pid,
        "artifacts",
        source.state.manuscript.sha256,
      ),
    );
    await page.getByRole("button", { name: "Upload revision" }).click();
    await page.getByLabel("Manuscript PDF (up to 12 MB)").setInputFiles({
      name: "synthetic-review-copy.pdf",
      mimeType: "application/pdf",
      buffer,
    });
    await page
      .getByLabel("Change note")
      .fill("Attached a synthetic test manuscript");
    await page.getByRole("button", { name: "Save to workspace" }).click();
    await page
      .getByText("synthetic-review-copy.pdf", { exact: true })
      .waitFor();
    await page.waitForFunction(
      () => document.querySelector("canvas")?.width > 500,
    );
  });
  await check(
    "new experiment and task discussions use their own targets",
    async () => {
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Add experiment", exact: true })
        .click();
      await page
        .getByLabel("Title", { exact: true })
        .fill("Narrative interview coding");
      await page
        .getByLabel("Research question or narrative evidence")
        .fill("Which themes recur in the illustrative interviews?");
      await page.getByRole("button", { name: "Save to workspace" }).click();
      await page
        .getByRole("heading", { name: "Narrative interview coding" })
        .waitFor();
      await page.getByRole("button", { name: "Discuss", exact: true }).click();
      await page
        .getByLabel("Add a review note")
        .fill("Review the coding criteria");
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .locator(".comment")
        .getByText("Review the coding criteria", { exact: true })
        .waitFor();
      await page.getByRole("button", { name: /^Pending/ }).click();
      await page.getByRole("button", { name: "Add task", exact: true }).click();
      await page
        .getByLabel("Title", { exact: true })
        .fill("Document coding criteria");
      await page.getByRole("button", { name: "Save to workspace" }).click();
      await page
        .getByText("Document coding criteria", { exact: true })
        .waitFor();
      await page.getByRole("button", { name: "Discuss", exact: true }).click();
      await page
        .getByLabel("Add a review note")
        .fill("Include two illustrative examples");
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .locator(".comment")
        .getByText("Include two illustrative examples", { exact: true })
        .waitFor();
      await page.getByRole("button", { name: "Paper", exact: true }).click();
      assert.equal(
        await page
          .getByText("Include two illustrative examples", { exact: true })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByText("Review the coding criteria", { exact: true })
          .count(),
        0,
      );
    },
  );
  await check("token creation and immediate revocation", async () => {
    await page.getByRole("button", { name: /Account & agents/ }).click();
    await page
      .getByLabel("New agent for the selected paper")
      .fill("BrowserAgent");
    await page.getByRole("button", { name: "Create scoped token" }).click();
    const field = page.getByLabel("New agent token");
    await field.waitFor();
    const issued = await field.inputValue();
    assert.ok(issued.length > 30);
    const r = await fetch(base + "/api/papers/", {
      headers: { Authorization: "Bearer " + issued },
    });
    assert.equal(r.status, 200);
    const list = await r.json();
    assert.equal(list.length, 1);
    await page
      .locator(".agent-row")
      .filter({ hasText: "BrowserAgent" })
      .getByRole("button", { name: "Revoke" })
      .click();
    await page
      .locator(".agent-row")
      .filter({ hasText: "BrowserAgent" })
      .getByText(/^Revoked /)
      .waitFor();
    assert.equal(
      (
        await fetch(base + "/api/papers/", {
          headers: { Authorization: "Bearer " + issued },
        })
      ).status,
      401,
    );
    await page.getByRole("button", { name: "Close", exact: true }).click();
  });
  await check("mobile layout without document overflow", async () => {
    await page.getByLabel("Selected paper").selectOption(pid);
    await page
      .getByRole("heading", {
        name: "Measuring urban canopy cooling",
        exact: true,
      })
      .waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForFunction(
      () => document.querySelector("canvas")?.width > 500,
    );
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    await page.screenshot({
      path: resolve(output, "workspace-mobile.png"),
      fullPage: true,
    });
  });
  await page.setViewportSize({ width: 1500, height: 1100 });
  apiBranch = "master";
  async function editTitle(title, note) {
    await page.getByRole("button", { name: "Edit details" }).click();
    await page.getByLabel("Title", { exact: true }).fill(title);
    await page.getByLabel("Change note").fill(note);
    await page.getByRole("button", { name: "Save to workspace" }).click();
    await page.getByRole("heading", { name: title, exact: true }).waitFor();
  }
  await check(
    "branch creation and independent manuscript metadata",
    async () => {
      await page
        .getByRole("button", { name: "Branch from this revision" })
        .click();
      await page.getByLabel("New branch name").fill("draft/canopy-review");
      await page
        .getByLabel("Branch purpose")
        .fill("Review canopy wording independently");
      await page.getByRole("button", { name: "Save to workspace" }).click();
      await page.waitForFunction(
        () =>
          document.querySelector('select[aria-label="Workspace branch"]')
            ?.value === "draft/canopy-review",
      );
      await editTitle("Canopy review branch", "Proposed a branch title");
      assert.equal(
        (await api(`papers/${pid}/`)).state.title,
        "Measuring urban canopy cooling",
      );
      await page.getByLabel("Workspace branch").selectOption("master");
      await page
        .getByRole("heading", {
          name: "Measuring urban canopy cooling",
          exact: true,
        })
        .waitFor();
      const current = await rootApi(`papers/${pid}/`);
      await rootApi(`papers/${pid}/changes/`, "POST", {
        expected_head: current.id,
        note: "Root edited the integration branch title",
        command: { type: "metadata", title: "Canopy master revision" },
      });
      await page.getByRole("button", { name: "Refresh workspace" }).click();
      await page
        .getByRole("heading", { name: "Canopy master revision", exact: true })
        .waitFor();
    },
  );
  await check("merge conflict choices persist across page reload", async () => {
    await page.getByRole("button", { name: "History", exact: true }).click();
    await page.getByRole("button", { name: "Review a merge" }).click();
    await page
      .getByLabel("Source branch", { exact: true })
      .selectOption("draft/canopy-review");
    await page
      .getByLabel("Target branch", { exact: true })
      .selectOption("master");
    await page
      .getByLabel("Why merge these changes?")
      .fill("Resolve both title edits");
    await page.getByRole("button", { name: "Open merge review" }).click();
    await page
      .getByRole("heading", { name: "Review: draft/canopy-review → master" })
      .waitFor();
    assert.equal(await page.locator(".conflict-card").count(), 1);
    assert.equal(
      await page
        .getByRole("button", { name: "Merge into master", exact: true })
        .count(),
      0,
    );
    await page.getByLabel("Conflict choice").selectOption("custom");
    await page
      .getByRole("textbox", { name: "Combined text", exact: true })
      .fill("Reviewed urban canopy cooling");
    await page
      .getByLabel("Reason for this choice")
      .fill("Preserves the shared study subject");
    await page.getByRole("button", { name: "Save decision" }).click();
    await page.getByText("Decision saved", { exact: true }).waitFor();
    await page
      .getByLabel("Comment on this merge")
      .fill("I checked the naming against both drafts.");
    await page.getByRole("button", { name: "Post review comment" }).click();
    await page
      .locator(".merge-discussion .comment")
      .getByText("I checked the naming against both drafts.", { exact: true })
      .waitFor();
    await page.reload();
    await page
      .getByRole("heading", { name: "Canopy master revision", exact: true })
      .waitFor();
    await page.getByRole("button", { name: "History", exact: true }).click();
    await page
      .locator(".proposal-item")
      .filter({ hasText: "draft/canopy-review → master" })
      .click();
    await page.getByText("Decision saved", { exact: true }).waitFor();
    assert.equal(
      await page
        .getByRole("textbox", { name: "Combined text", exact: true })
        .inputValue(),
      "Reviewed urban canopy cooling",
    );
    await page.screenshot({
      path: resolve(output, "merge-review-desktop.png"),
      fullPage: true,
    });
  });
  await check(
    "stale merge requires recomputation before reviewed completion",
    async () => {
      const before = await rootApi(`papers/${pid}/`);
      await rootApi(`papers/${pid}/changes/`, "POST", {
        expected_head: before.id,
        note: "Root added review evidence",
        command: {
          type: "comment",
          body: "Evidence added after merge preview",
        },
      });
      await rootApi(`papers/${pid}/changes/`, "POST", {
        expected_head: before.id, note: "Content changed after review",
        command: {type:"metadata", title:before.state.title, description:"Updated evidence context"},
      });
      await page.getByRole("button", { name: "Refresh workspace" }).click();
      await page.getByRole("button", { name: "Recompute review" }).waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Merge into master", exact: true })
          .count(),
        0,
      );
      await page.getByRole("button", { name: "Recompute review" }).click();
      await page.getByLabel("Conflict choice").waitFor();
      await page.waitForFunction(
        () => document.querySelector(".conflict-card select")?.value === "",
      );
      await page.getByLabel("Conflict choice").selectOption("custom");
      await page
        .getByRole("textbox", { name: "Combined text", exact: true })
        .fill("Reviewed urban canopy cooling");
      await page
        .getByLabel("Reason for this choice")
        .fill("Rechecked the new evidence and retained the combined title");
      await page.getByRole("button", { name: "Save decision" }).click();
      await page.getByText("Decision saved", { exact: true }).waitFor();
      const rootPage = await rootContext.newPage();
      await rootPage.goto(base);
      await rootPage
        .getByRole("heading", { name: "Canopy master revision", exact: true })
        .waitFor();
      await rootPage
        .getByRole("button", { name: "History", exact: true })
        .click();
      await rootPage
        .locator(".proposal-item")
        .filter({ hasText: "draft/canopy-review → master" })
        .click();
      await rootPage.getByText("Decision saved", { exact: true }).waitFor();
      await rootPage
        .getByLabel(
          "I reviewed the combined workspace, selected evidence, and conflict decisions.",
        )
        .check();
      await rootPage
        .getByRole("button", { name: "Merge into master", exact: true })
        .click();
      await rootPage
        .getByRole("heading", {
          name: "Reviewed urban canopy cooling",
          exact: true,
        })
        .waitFor();
      await page.getByRole("button", { name: "Refresh workspace" }).click();
      await page
        .getByRole("heading", {
          name: "Reviewed urban canopy cooling",
          exact: true,
        })
        .waitFor();
      const head = await api(`papers/${pid}/`);
      assert.equal(head.parents.length, 3);
      assert.equal(head.actor.deletion_admin, true);
      assert.ok(
        Object.values((await api(`papers/${pid}/discussions/?branch=${encodeURIComponent(apiBranch)}`)).threads).some((t) =>
          t.comments.some(
            (c) => c.body === "Evidence added after merge preview",
          ),
        ),
      );
      assert.equal(
        (await api(`papers/${pid}/?branch=draft/canopy-review`)).state.title,
        "Canopy review branch",
      );
      await page
        .getByLabel("Commit graph with branch and merge connections")
        .waitFor();
      assert.ok((await page.locator(".commit-graph path").count()) > 10);
      await page
        .locator(".history")
        .screenshot({ path: resolve(output, "branch-history.png") });
    },
  );
  await check(
    "restore from history creates a branch and keeps later master work",
    async () => {
      const first = (await api(`papers/${pid}/history/`)).items[0];
      await page.getByLabel("Workspace revision").selectOption(first.id);
      await page.getByRole("button", { name: "Paper", exact: true }).click();
      await page
        .getByRole("heading", { name: "A place for your manuscript" })
        .waitFor();
      await page
        .getByRole("button", { name: "Branch from this revision" })
        .click();
      await page.getByLabel("New branch name").fill("restored/first-draft");
      await page
        .getByLabel("Branch purpose")
        .fill(
          "Explore the original empty workspace while retaining later work",
        );
      await page.getByRole("button", { name: "Save to workspace" }).click();
      await page.waitForFunction(
        () =>
          document.querySelector('select[aria-label="Workspace branch"]')
            ?.value === "restored/first-draft",
      );
      await page
        .getByRole("heading", { name: "A place for your manuscript" })
        .waitFor();
      assert.equal(
        (await api(`papers/${pid}/`)).state.title,
        "Reviewed urban canopy cooling",
      );
      const restored = await api(`papers/${pid}/?branch=restored/first-draft`);
      assert.equal(restored.parent, first.id);
      assert.deepEqual(restored.state.threads, {});
      assert.equal(restored.state.manuscript, null);
    },
  );
  await page.getByLabel("Workspace branch").selectOption("master");
  await page.getByRole("button", { name: "Paper", exact: true }).click();
  const manuscriptBody = String.raw`\documentclass{article}
\usepackage{amsmath,amssymb,geometry,graphicx,booktabs,hyperref}
\geometry{margin=1in}
\title{\papertitle}
\author{}\date{}
\begin{document}
\maketitle
\section{Abstract}
This revised synthetic manuscript explains the sampling protocol.
\section{Method}
Keep original evidence and record the review decision.
\[ E = mc^2 \]
\end{document}`;
  await check(
    "correcting imported LaTeX back to its starting text allows Done and a real commit, with explicit validation",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      const master = await api(`papers/${pid}/?branch=master`);
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      let editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      let body = editor.getByLabel("Manuscript text", { exact: true });
      await page.waitForFunction(() =>
        document
          .querySelector('textarea[aria-label="Manuscript text"]')
          ?.value.includes("fictional study"),
      );
      const original = await body.inputValue();
      await body.fill(
        original.replace(
          "\\end{document}",
          "\\undefinedPaperCommand\n\\end{document}",
        ),
      );
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByRole("alert")
        .filter({ hasText: "Undefined control sequence" })
        .waitFor();
      await body.fill(original);
      await editor.getByRole("alert").waitFor({ state: "detached" });
      const done = editor.getByRole("button", { name: "Done", exact: true });
      assert.ok(
        await done.isEnabled(),
        "Corrected imported source must remain compilable even when it matches the opening text",
      );
      await editor.getByLabel("Draft branch name", { exact: true }).fill("");
      assert.ok(
        await done.isEnabled(),
        "Branch validation must explain the problem instead of disabling Done",
      );
      await done.click();
      await editor.getByLabel("Commit comment", { exact: true }).waitFor();
      await editor
        .getByText("Enter a name for the new branch.", { exact: true })
        .waitFor();
      const commit = editor.getByRole("button", {
        name: "Commit changes",
        exact: true,
      });
      assert.ok(await commit.isDisabled());
      await editor
        .getByLabel("Draft branch name", { exact: true })
        .fill("draft/corrected-import");
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Save corrected converted LaTeX source");
      await commit.click();
      await editor.waitFor({ state: "detached" });
      const saved = await api(`papers/${pid}/?branch=draft/corrected-import`);
      assert.equal(saved.state.manuscript.source.body, original);
      assert.equal(saved.state.manuscript.source.format, "latex");
      assert.equal(
        (await api(`papers/${pid}/history/`)).items.length,
        before + 1,
      );
      assert.equal((await api(`papers/${pid}/?branch=master`)).id, master.id);
      // An actual no-op can still be reviewed, with an explicit commit restriction.
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      editor = page.getByRole("dialog", { name: "Edit paper", exact: true });
      body = editor.getByLabel("Manuscript text", { exact: true });
      await body.waitFor();
      await body.fill("");
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByRole("alert")
        .filter({ hasText: "Add manuscript text before continuing." })
        .waitFor();
      await body.fill(original);
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByText(
          "No paper changes to commit. Use Back to editing to make a change.",
          { exact: true },
        )
        .waitFor();
      assert.ok(
        await editor
          .getByRole("button", { name: "Commit changes", exact: true })
          .isDisabled(),
      );
      await editor
        .getByRole("button", { name: "Back to editing", exact: true })
        .click();
      await editor
        .getByLabel("Paper title", { exact: true })
        .fill("Corrected imported manuscript");
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Update the converted manuscript title");
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await editor.waitFor({ state: "detached" });
      const amended = await api(`papers/${pid}/?branch=draft/corrected-import`);
      assert.equal(amended.state.title, "Corrected imported manuscript");
      assert.equal(amended.parent, saved.id);
      assert.equal(
        (await api(`papers/${pid}/history/`)).items.length,
        before + 2,
      );
      await page
        .getByLabel("Workspace branch", { exact: true })
        .selectOption("master");
      await page
        .getByRole("heading", {
          name: "Reviewed urban canopy cooling",
          exact: true,
        })
        .waitFor();
    },
  );
  await check(
    "opening a PDF-only paper shows its title and body without creating a draft change",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await page.waitForFunction(() =>
        document
          .querySelector('textarea[aria-label="Manuscript text"]')
          ?.value.includes("fictional study"),
      );
      assert.equal(
        await editor.getByLabel("Paper title", { exact: true }).inputValue(),
        "Measuring urban canopy cooling",
      );
      assert.ok(
        !(
          await editor
            .getByLabel("Manuscript text", { exact: true })
            .inputValue()
        ).includes("Measuring urban\ncanopy cooling"),
      );
      assert.equal(
        await editor
          .getByLabel("Workspace description", { exact: true })
          .count(),
        0,
      );
      assert.equal(await editor.locator(".editor-preview").count(), 0);
      assert.ok(
        await editor
          .getByRole("button", { name: "Done", exact: true })
          .isEnabled(),
      );
      await editor.screenshot({
        path: resolve(output, "paper-editor-text.png"),
      });
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor.waitFor({ state: "detached" });
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
    },
  );
  await check(
    "edit paper loads PDF text, previews without publishing, then asks for a commit comment",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await page.waitForFunction(() =>
        document
          .querySelector('textarea[aria-label="Manuscript text"]')
          ?.value.includes("fictional study"),
      );
      assert.equal(
        await editor
          .getByLabel("Save changes to", { exact: true })
          .inputValue(),
        "new",
      );
      await editor
        .getByLabel("Draft branch name")
        .fill("draft/manuscript-edit");
      await editor
        .getByLabel("Paper title", { exact: true })
        .fill("Edited canopy manuscript");
      await editor
        .getByLabel("Manuscript text", { exact: true })
        .fill(manuscriptBody);
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      await editor
        .getByText("Loading manuscript…", { exact: true })
        .waitFor({ state: "hidden" });
      await editor
        .getByLabel("Search manuscript", { exact: true })
        .fill("sampling protocol");
      await editor.getByRole("button", { name: "Find", exact: true }).click();
      await editor.getByText("Match on page 1", { exact: true }).waitFor();
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor.getByLabel("Commit comment", { exact: true }).waitFor();
      await editor
        .getByRole("button", { name: "View diff", exact: true })
        .click();
      const diff = editor.getByRole("region", { name: "Source diff" });
      await diff.waitFor();
      assert.ok(
        (await diff.locator(".removed").allTextContents()).some((s) =>
          s.includes("Measuring urban canopy cooling"),
        ),
      );
      assert.ok(
        (await diff.locator(".added").allTextContents()).some((s) =>
          s.includes("Edited canopy manuscript"),
        ),
      );
      assert.ok(
        (await diff.locator(".added").allTextContents()).some((s) =>
          s.includes("E = mc^2"),
        ),
      );
      await editor.screenshot({
        path: resolve(output, "paper-editor-diff.png"),
      });
      await editor
        .getByRole("button", { name: "Hide diff", exact: true })
        .click();
      assert.ok(
        await editor
          .getByRole("button", { name: "Commit changes", exact: true })
          .isDisabled(),
      );
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Clarified the manuscript and sampling method");
      await editor.getByRole("button", { name: "Back to editing" }).click();
      assert.equal(
        await editor
          .getByLabel("Manuscript text", { exact: true })
          .inputValue(),
        manuscriptBody,
      );
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor.getByLabel("Commit comment", { exact: true }).waitFor();
      await editor.screenshot({
        path: resolve(output, "paper-editor-desktop.png"),
      });
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "Edited canopy manuscript", exact: true })
        .waitFor();
      await editor.waitFor({ state: "detached" });
      const saved = await api(`papers/${pid}/?branch=draft/manuscript-edit`);
      assert.equal(saved.state.manuscript.source.body, manuscriptBody);
      assert.equal(saved.note, "Clarified the manuscript and sampling method");
      assert.equal(
        (await api(`papers/${pid}/history/`)).items.length,
        before + 1,
      );
      assert.equal(
        (await api(`papers/${pid}/?branch=master`)).state.title,
        "Reviewed urban canopy cooling",
      );
    },
  );
  await check(
    "Done retries failed compilation and recovers after corrections without allowing invalid commits",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      const body = editor.getByLabel("Manuscript text", { exact: true });
      const done = editor.getByRole("button", { name: "Done", exact: true });
      const corrected = manuscriptBody.replace(
        "sampling protocol",
        "corrected retry protocol",
      );
      const broken = corrected.replace(
        "\\end{document}",
        "\\undefinedPaperCommand\n\\end{document}",
      );
      await body.fill(broken);
      await done.click();
      await editor
        .getByRole("alert")
        .filter({ hasText: "Undefined control sequence" })
        .waitFor();
      assert.ok(await body.isEditable());
      assert.ok(
        await done.isEnabled(),
        "Done must remain available to retry a failed compilation",
      );
      const retryResponse = page.waitForResponse(
        (r) => r.url().endsWith("/edit/preview/") && r.status() === 400,
      );
      await done.click();
      await retryResponse;
      await editor
        .getByRole("alert")
        .filter({ hasText: "Undefined control sequence" })
        .waitFor();
      assert.equal(
        await editor.getByLabel("Commit comment", { exact: true }).count(),
        0,
      );
      await body.fill(corrected);
      await editor.getByRole("alert").waitFor({ state: "detached" });
      assert.ok(await done.isEnabled());
      await done.click();
      const comment = editor.getByLabel("Commit comment", { exact: true });
      await comment.waitFor();
      const commit = editor.getByRole("button", {
        name: "Commit changes",
        exact: true,
      });
      assert.ok(await commit.isDisabled());
      await comment.fill("Corrected the draft after the compilation error");
      assert.ok(await commit.isEnabled());
      // A later failed check of previously compiled source must also be retried.
      await editor
        .getByRole("button", { name: "Back to editing", exact: true })
        .click();
      const previewPath = `**/api/papers/${pid}/edit/preview/`;
      await page.route(previewPath, (route) =>
        route.fulfill({
          status: 503,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Temporary compiler unavailability" }),
        }),
      );
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor
        .getByRole("alert")
        .filter({ hasText: "Temporary compiler unavailability" })
        .waitFor();
      await page.unroute(previewPath);
      assert.ok(await done.isEnabled());
      const recovered = page.waitForResponse(
        (r) => r.url().endsWith("/edit/preview/") && r.status() === 200,
      );
      await done.click();
      await recovered;
      await comment.waitFor();
      assert.equal(
        await comment.inputValue(),
        "Corrected the draft after the compilation error",
      );
      assert.ok(await commit.isEnabled());
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
    },
  );
  await check(
    "idle LaTeX compilation updates preview and failed builds preserve the draft and last good PDF",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      const body = editor.getByLabel("Manuscript text", { exact: true });
      await body.waitFor();
      await editor
        .getByLabel("Continuous preview (after 3 seconds idle)", {
          exact: true,
        })
        .check();
      const changed = manuscriptBody.replace(
        "sampling protocol",
        "automatic preview protocol",
      );
      await body.fill(changed);
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      const goodPdf = await editor.locator(".editor-preview canvas").count();
      assert.ok(goodPdf > 0);
      await editor
        .getByLabel("Continuous preview (after 3 seconds idle)", {
          exact: true,
        })
        .uncheck();
      const broken = changed.replace(
        "\\end{document}",
        "\\undefinedPaperCommand\n\\end{document}",
      );
      await body.fill(broken);
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor
        .getByRole("alert")
        .filter({ hasText: "Undefined control sequence" })
        .waitFor();
      assert.equal(await body.inputValue(), broken);
      await editor
        .getByText("Preview needs updating", { exact: true })
        .waitFor();
      assert.equal(
        await editor.locator(".editor-preview canvas").count(),
        goodPdf,
      );
      assert.ok(
        await editor
          .getByRole("button", { name: "Done", exact: true })
          .isEnabled(),
      );
      await editor
        .getByText(
          "This draft cannot be committed until it compiles successfully.",
          { exact: true },
        )
        .waitFor();
      assert.equal(
        await editor.getByLabel("Commit comment", { exact: true }).count(),
        0,
      );
      await body.fill(changed);
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      await editor.screenshot({
        path: resolve(output, "paper-editor-latex.png"),
      });
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
    },
  );
  await check(
    "temporary PDF follows the edited source page, recompiles after idle, and preserves manual navigation when following is off",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      const body = editor.getByLabel("Manuscript text", { exact: true });
      const source =
        "\\documentclass{article}\n\\begin{document}\nFirst page text.\n\\newpage\nSecond page text.\n\\newpage\n" +
        "% A source comment\n".repeat(45) +
        "Third page text.\n\\end{document}";
      const caretAt = async (text) =>
        body.evaluate((el, text) => {
          el.focus();
          const offset = el.value.indexOf(text) + text.length;
          el.setSelectionRange(offset, offset);
          el.dispatchEvent(
            new KeyboardEvent("keyup", { key: "ArrowRight", bubbles: true }),
          );
        }, text);
      const waitPage = async (n) => {
        await editor.getByText("Matches this draft", { exact: true }).waitFor();
        await editor
          .locator(`.editor-preview canvas[aria-label="Manuscript page ${n}"]`)
          .waitFor();
        await editor
          .locator(".editor-preview .pdf-tools")
          .getByText(`${n} / 3`, { exact: true })
          .waitFor();
      };
      await body.fill(source);
      await caretAt("Third page text.");
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await waitPage(3);
      assert.match(
        await editor
          .locator(".editor-preview a[download]")
          .getAttribute("href"),
        /^blob:/,
      );
      await caretAt("Second page text.");
      await waitPage(2);
      await editor
        .getByLabel("Continuous preview (after 3 seconds idle)", {
          exact: true,
        })
        .check();
      await caretAt("Second page text.");
      await body.pressSequentially(" Added here.");
      await waitPage(2);
      await editor.getByLabel("Follow edited line", { exact: true }).uncheck();
      await editor
        .getByRole("button", { name: "Next page", exact: true })
        .click();
      await waitPage(3);
      await caretAt("Second page text.");
      await body.pressSequentially(" Another edit.");
      await waitPage(3);
      await editor
        .getByRole("button", { name: "Go to current edit", exact: true })
        .click();
      await waitPage(2);
      await editor.getByLabel("Follow edited line", { exact: true }).check();
      await caretAt("Third page text.");
      await waitPage(3);
      // The preview remains alongside the active text while long source scrolls.
      await editor.evaluate((el) => {
        el.scrollTop = 900;
      });
      const headerBox = await editor
        .locator(".paper-editor-header")
        .boundingBox();
      const previewBox = await editor.locator(".editor-preview").boundingBox();
      assert.ok(previewBox.y >= headerBox.y + headerBox.height);
      assert.ok(
        previewBox.y + previewBox.height <= page.viewportSize().height + 1,
      );
      await editor.screenshot({
        path: resolve(output, "paper-editor-follow.png"),
      });
      await editor.getByLabel("Follow edited line", { exact: true }).uncheck();
      await body.fill(
        "\\documentclass{article}\n\\begin{document}\nOnly one page now.\n\\end{document}",
      );
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      await editor
        .locator(".editor-preview .pdf-tools")
        .getByText("1 / 1", { exact: true })
        .waitFor();
      // A failed idle compile keeps the last PDF but cannot advance to a commit.
      await body.fill(
        "\\documentclass{article}\n\\begin{document}\n\\undefinedPaperCommand\n\\end{document}",
      );
      await editor
        .getByRole("alert")
        .filter({ hasText: "Undefined control sequence" })
        .waitFor();
      assert.ok(
        await editor
          .getByRole("button", { name: "Done", exact: true })
          .isEnabled(),
      );
      await editor
        .locator(".editor-preview .pdf-tools")
        .getByText("1 / 1", { exact: true })
        .waitFor();
      await editor
        .getByRole("button", { name: "Hide PDF preview", exact: true })
        .click();
      await editor
        .getByRole("button", { name: "View temporary PDF", exact: true })
        .click();
      await editor.locator(".editor-preview canvas").waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      await editor.locator(".editor-preview").scrollIntoViewIfNeeded();
      await editor
        .locator(".editor-preview .pdf-tools")
        .getByText("1 / 1", { exact: true })
        .waitFor();
      await page.waitForFunction(
        () => document.querySelector(".editor-preview canvas")?.width > 500,
      );
      await editor.screenshot({
        path: resolve(output, "paper-editor-follow-mobile.png"),
      });
      assert.ok(
        await page.evaluate(
          () =>
            document.querySelector(".paper-editor-overlay").scrollWidth <=
            innerWidth,
        ),
      );
      await page.setViewportSize({ width: 1440, height: 1000 });
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
    },
  );
  await check(
    "an older compile response never marks newer typing as compiled",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      const body = editor.getByLabel("Manuscript text", { exact: true });
      const first = manuscriptBody.replace(
        "sampling protocol",
        "delayed compile protocol",
      );
      const second = first.replace(
        "delayed compile protocol",
        "newer typing protocol",
      );
      await body.fill(first);
      let release, received;
      const held = new Promise((resolve) => {
        release = resolve;
      });
      const ready = new Promise((resolve) => {
        received = resolve;
      });
      const path = `**/api/papers/${pid}/edit/preview/`;
      await page.route(path, async (route) => {
        const response = await route.fetch();
        received();
        await held;
        await route.fulfill({ response });
      });
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await ready;
      assert.ok(await body.isEditable());
      await body.fill(second);
      release();
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .waitFor();
      assert.equal(
        await editor.getByText("Matches this draft", { exact: true }).count(),
        0,
      );
      await page.unroute(path);
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      assert.equal(await body.inputValue(), second);
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
    },
  );
  await check(
    "existing branch selection and stale draft recovery preserve both histories",
    async () => {
      const original = await api(`papers/${pid}/?branch=draft/manuscript-edit`);
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await editor
        .getByLabel("Edit branch", { exact: true })
        .selectOption("draft/canopy-review");
      await page.waitForFunction(
        () =>
          document.querySelector('[aria-label="Paper title"]')?.value ===
          "Measuring urban canopy cooling",
      );
      await editor
        .getByLabel("Edit branch", { exact: true })
        .selectOption("draft/manuscript-edit");
      await page.waitForFunction(() =>
        document
          .querySelector('textarea[aria-label="Manuscript text"]')
          ?.value.includes("sampling protocol"),
      );
      const revised = manuscriptBody.replace(
        "\\end{document}",
        "\\section{Limitations}\nThis remains synthetic evidence.\n\\end{document}",
      );
      await editor.getByLabel("Manuscript text", { exact: true }).fill(revised);
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Added a limitations paragraph");
      const concurrent = await humanApi(
        `papers/${pid}/changes/`,
        "POST",
        {
          branch: "draft/manuscript-edit",
          expected_head: original.id,
          note: "Owner changes content in another session",
          command: {
            type: "metadata",
            title: original.state.title,
            description: "Concurrent content update",
          },
        },
        crypto.randomUUID(),
      );
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await page.getByRole("button", { name: "Close conflict review" }).click();
      await editor
        .getByText("Your draft has been kept.", { exact: true })
        .waitFor();
      await editor.getByRole("button", { name: "Back to editing" }).click();
      assert.equal(
        await editor
          .getByLabel("Manuscript text", { exact: true })
          .inputValue(),
        revised,
      );
      await editor
        .getByLabel("Save changes to", { exact: true })
        .selectOption("new");
      await editor.getByLabel("Draft branch name").fill("draft/recovered-edit");
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await editor.waitFor({ state: "detached" });
      assert.equal(
        (await api(`papers/${pid}/?branch=draft/manuscript-edit`)).id,
        concurrent.id,
      );
      const saved = await api(`papers/${pid}/?branch=draft/recovered-edit`);
      assert.equal(saved.parent, original.id);
      assert.equal(saved.state.manuscript.source.body, revised);
    },
  );
  await check(
    "cancelled drafts publish nothing and editor fits a mobile viewport",
    async () => {
      const before = (await api(`papers/${pid}/history/`)).items.length;
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await editor
        .getByLabel("Paper title", { exact: true })
        .fill("Unsaved paper title");
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor
        .getByRole("button", { name: "Keep editing", exact: true })
        .click();
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await page.evaluate(
          () =>
            document.querySelector(".paper-editor-overlay").scrollWidth <=
            innerWidth + 1,
        ),
      );
      await editor.screenshot({
        path: resolve(output, "paper-editor-mobile.png"),
      });
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      assert.equal((await api(`papers/${pid}/history/`)).items.length, before);
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );
  await check(
    "human root edits master directly with a required commit comment",
    async () => {
      const rootPage = await rootContext.newPage();
      await rootPage.goto(base);
      await rootPage
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = rootPage.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await editor
        .getByLabel("Manuscript text", { exact: true })
        .fill(
          manuscriptBody.replace(
            "sampling protocol",
            "root-reviewed sampling protocol",
          ),
        );
      await editor
        .getByLabel("Paper title", { exact: true })
        .fill("Root-reviewed canopy manuscript");
      assert.equal(
        await editor
          .getByLabel("Save changes to", { exact: true })
          .inputValue(),
        "existing",
      );
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Root publishes the reviewed manuscript");
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await editor.waitFor({ state: "detached" });
      const master = await api(`papers/${pid}/?branch=master`);
      assert.equal(master.actor.deletion_admin, true);
      assert.equal(master.state.title, "Root-reviewed canopy manuscript");
      assert.equal(
        (await api(`papers/${pid}/?branch=draft/recovered-edit`)).state.title,
        "Edited canopy manuscript",
      );
    },
  );
  await check(
    "Git diff compares arbitrary branch commits, reverses direction and downloads the exact patch",
    async () => {
      const before = await api(`papers/${pid}/history/`);
      const master = await api(`papers/${pid}/?branch=master`);
      const draft = await api(`papers/${pid}/?branch=draft/recovered-edit`);
      await page.reload();
      await page.getByRole("button", { name: "Git diff", exact: true }).click();
      const dialog = page.getByRole("dialog", {
        name: "Compare commits",
        exact: true,
      });
      await dialog
        .getByLabel("From branch", { exact: true })
        .selectOption("master");
      await dialog
        .getByLabel("From commit", { exact: true })
        .selectOption(master.id);
      await dialog
        .getByLabel("To branch", { exact: true })
        .selectOption("draft/recovered-edit");
      await dialog
        .getByLabel("To commit", { exact: true })
        .selectOption(draft.id);
      const diff = dialog.getByLabel("Commit diff", { exact: true });
      await diff.filter({ hasText: "Limitations" }).waitFor();
      assert.ok(
        (await diff.locator(".removed").allTextContents()).some((s) =>
          s.includes("root-reviewed sampling protocol"),
        ),
      );
      assert.ok(
        (await diff.locator(".added").allTextContents()).some((s) =>
          s.includes("Limitations"),
        ),
      );
      assert.ok(
        (
          await dialog
            .getByRole("link", { name: "Open From PDF" })
            .getAttribute("href")
        ).includes(master.state.manuscript.sha256),
      );
      assert.ok(
        (
          await dialog
            .getByRole("link", { name: "Open To PDF" })
            .getAttribute("href")
        ).includes(draft.state.manuscript.sha256),
      );
      await dialog.screenshot({
        path: resolve(output, "commit-comparison.png"),
      });
      const expected = await api(
        `papers/${pid}/compare/?from=${master.id}&to=${draft.id}`,
      );
      const downloadPromise = page.waitForEvent("download");
      await dialog.getByRole("button", { name: "Download Git patch" }).click();
      const download = await downloadPromise;
      await download.saveAs(resolve(output, "commit-comparison.diff"));
      assert.equal(
        readFileSync(resolve(output, "commit-comparison.diff"), "utf8"),
        expected.raw_patch.text,
      );
      await dialog.getByRole("button", { name: "Swap revisions" }).click();
      await diff.filter({ hasText: "Limitations" }).waitFor();
      assert.ok(
        (await diff.locator(".added").allTextContents()).some((s) =>
          s.includes("root-reviewed sampling protocol"),
        ),
      );
      assert.ok(
        (await diff.locator(".removed").allTextContents()).some((s) =>
          s.includes("Limitations"),
        ),
      );
      await dialog.getByRole("button", { name: /workspace\.json/ }).click();
      await dialog
        .getByText(
          "Workspace snapshot formatted for readability. The raw Git patch preserves the exact stored files.",
        )
        .waitFor();
      assert.ok((await diff.textContent()).includes('"title"'));
      await dialog
        .getByRole("button", { name: "Raw Git patch", exact: true })
        .click();
      assert.ok(
        (await diff.textContent()).includes("diff --git a/manuscript.tex"),
      );
      await dialog.getByRole("button", { name: "Close comparison" }).click();
      assert.deepEqual(await api(`papers/${pid}/history/`), before);
      assert.equal(
        await page.getByLabel("Workspace branch", { exact: true }).inputValue(),
        "master",
      );
    },
  );
  await check(
    "Git diff includes all branches, inherited revisions, empty comparisons and mobile layout",
    async () => {
      const records = (await api(`papers/${pid}/history/`)).items;
      const first = records[0];
      await page.getByRole("button", { name: "History", exact: true }).click();
      await page.getByRole("button", { name: "Git diff", exact: true }).click();
      const dialog = page.getByRole("dialog", {
        name: "Compare commits",
        exact: true,
      });
      await dialog
        .getByLabel("From branch", { exact: true })
        .selectOption("draft/recovered-edit");
      assert.ok(
        await dialog
          .getByLabel("From commit", { exact: true })
          .locator(`option[value="${first.id}"]`)
          .count(),
      );
      await dialog.getByLabel("From branch", { exact: true }).selectOption("");
      await dialog.getByLabel("To branch", { exact: true }).selectOption("");
      assert.equal(
        await dialog
          .getByLabel("From commit", { exact: true })
          .locator("option")
          .count(),
        records.length,
      );
      await dialog
        .getByLabel("From commit", { exact: true })
        .selectOption(first.id);
      await dialog
        .getByLabel("To commit", { exact: true })
        .selectOption(first.id);
      await dialog
        .getByText("No content differences", { exact: true })
        .waitFor();
      assert.equal(
        await dialog.getByLabel("Commit diff", { exact: true }).count(),
        0,
      );
      const review = records.find((r) => r.branch.startsWith("review/"));
      assert.ok(review);
      await dialog
        .getByLabel("To commit", { exact: true })
        .selectOption(review.id);
      await dialog.getByLabel("Commit diff", { exact: true }).waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await dialog.evaluate((el) => el.scrollWidth <= innerWidth + 1),
      );
      await dialog.screenshot({
        path: resolve(output, "commit-comparison-mobile.png"),
      });
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "detached" });
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );
  await sectionBrowserChecks({
    page,
    api: humanApi,
    rootApi,
    pid,
    output,
    check,
  });
  await evidenceBrowserChecks({
    page,
    api: humanApi,
    rootApi,
    pid,
    output,
    check,
    app,
    runtime,
    python,
  });
  await ownershipBrowserChecks({
    page,
    api: humanApi,
    rootApi,
    pid,
    output,
    check,
    sourceBranch: "draft/chart-evidence",
  });
  await themeBrowserChecks({
    page,
    api: humanApi,
    pid,
    fixture: credentials,
    output,
    check,
    sourceBranch: "draft/chart-evidence",
  });
  assert.deepEqual(errors, [], "Browser console errors");
  await preferenceBrowserChecks({
    page,
    api: humanApi,
    pid,
    fixture: credentials,
    output,
    check,
    sourceBranch: "draft/chart-evidence",
  });
  assert.deepEqual(errors, [], "Browser console errors after preferences");
  writeFileSync(
    resolve(output, "browser-summary.json"),
    JSON.stringify(
      {
        passed: count,
        browser: "Chromium",
        console_errors: errors,
        synthetic_only: true,
      },
      null,
      2,
    ),
  );
  process.stdout.write(
    `${count} browser scenarios passed; screenshots in test-results/.\n`,
  );
} catch (e) {
  writeFileSync(resolve(output, "server.log"), serverLog);
  writeFileSync(
    resolve(output, "browser-summary.json"),
    JSON.stringify(
      {
        passed: count,
        failed: true,
        error: String(e),
        console_errors: errors,
        synthetic_only: true,
      },
      null,
      2,
    ),
  );
  const failedPage = browser?.contexts()[0]?.pages()[0];
  if (failedPage)
    await failedPage
      .screenshot({ path: resolve(output, "failure.png"), fullPage: true })
      .catch(() => {});
  throw e;
} finally {
  await browser?.close();
  server.kill("SIGTERM");
  await new Promise((r) => server.once("exit", r));
  rmSync(runtime, { recursive: true, force: true });
}
