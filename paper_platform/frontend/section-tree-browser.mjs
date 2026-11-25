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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-section-tree-browser-"));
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
  const branch = "draft/section-tree";
  let current = await api(context, path + "branches/", "POST", {
    name: branch,
    from_branch: "master",
    base_commit: original.id,
    expected_head: original.id,
    note: "Section tree fixture",
  });
  const pdfPath = resolve(runtime, "section-paper.pdf");
  function makePDF(label) {
    execFileSync(
      python,
      [
        "-c",
        "from reportlab.pdfgen.canvas import Canvas; import sys; c=Canvas(sys.argv[1]); c.drawString(50,750,sys.argv[2]+' Methods'); c.showPage(); c.drawString(50,750,sys.argv[2]+' Results'); c.save()",
        pdfPath,
        label,
      ],
      { cwd: app, env, stdio: "pipe" },
    );
  }
  async function upload(label) {
    makePDF(label);
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await context.request.post(
      base + "/api/" + path + "manuscript/",
      {
        headers: {
          "X-CSRFToken": csrf,
          "Idempotency-Key": crypto.randomUUID(),
        },
        multipart: {
          branch,
          expected_head: (await head()).id,
          note: "Paper version " + label,
          file: {
            name: "paper.pdf",
            mimeType: "application/pdf",
            buffer: readFileSync(pdfPath),
          },
        },
      },
    );
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  }
  const head = () =>
    api(context, path + "?branch=" + encodeURIComponent(branch));
  const nav = page.locator(".sidebar nav");
  const section = (title) =>
    nav.getByRole("button", { name: title, exact: true });
  async function refresh() {
    await page.getByRole("button", { name: "Refresh workspace" }).click();
    await until(
      async () =>
        !(await page
          .getByRole("button", { name: "Refresh workspace" })
          .isDisabled()),
    );
  }
  current = await upload("First");
  await page.reload();
  await page
    .getByLabel("Workspace branch", { exact: true })
    .selectOption(branch);
  let resultsId, methodsId, firstExperiment, secondExperiment, beforeRemoval;
  await check(
    "create manually titled sections with a validated paper page in one commit",
    async () => {
      const before = await head();
      await page
        .getByRole("button", { name: "Add section", exact: true })
        .click();
      let dialog = page.getByRole("dialog", {
        name: "Add section",
        exact: true,
      });
      await dialog
        .getByLabel("Section title", { exact: true })
        .fill("3. Results");
      await dialog
        .getByLabel("Section description", { exact: true })
        .fill("Evidence supporting the results section");
      await dialog
        .getByLabel("Link to a page in the paper", { exact: true })
        .check();
      await dialog.getByText(/current paper has 2 pages/).waitFor();
      await dialog.getByLabel("Paper PDF page", { exact: true }).fill("2");
      await dialog
        .getByLabel("Commit comment", { exact: true })
        .fill("Connect results to paper page two");
      await dialog
        .getByRole("button", { name: "Save section", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      current = await head();
      assert.equal(current.parent, before.id);
      resultsId = Object.keys(current.state.tabs)[0];
      assert.equal(current.state.tabs[resultsId].paper_link.page, 2);
      assert.equal(
        current.state.tabs[resultsId].paper_link.commit_id,
        before.id,
      );
      await page
        .getByRole("button", { name: "Add section", exact: true })
        .click();
      dialog = page.getByRole("dialog", { name: "Add section", exact: true });
      await dialog
        .getByLabel("Section title", { exact: true })
        .fill("2. Methods");
      await dialog
        .getByRole("button", { name: "Save section", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      methodsId = Object.keys((await head()).state.tabs).find(
        (id) => id !== resultsId,
      );
      await section("3. Results").waitFor();
      await section("2. Methods").waitFor();
    },
  );
  await check(
    "create multiple experiments inside a section and navigate its child nodes",
    async () => {
      await section("3. Results").click();
      for (const title of ["Primary result", "Sensitivity analysis"]) {
        await page
          .getByRole("button", { name: "Add experiment", exact: true })
          .click();
        const dialog = page.getByRole("dialog", {
          name: "Add experiment",
          exact: true,
        });
        await dialog.getByLabel("Title", { exact: true }).fill(title);
        await dialog
          .getByLabel("Research question or narrative evidence", {
            exact: true,
          })
          .fill("Synthetic section navigation fixture");
        await dialog
          .getByRole("button", { name: "Save to workspace", exact: true })
          .click();
        await dialog.waitFor({ state: "detached" });
      }
      const record = await head(),
        ex = Object.values(record.state.experiments);
      firstExperiment = ex.find((e) => e.title === "Primary result");
      secondExperiment = ex.find((e) => e.title === "Sensitivity analysis");
      assert.ok(firstExperiment.tab_ids.includes(resultsId));
      assert.ok(secondExperiment.tab_ids.includes(resultsId));
      await nav
        .getByRole("button", {
          name: `Experiment ${secondExperiment.number}: Sensitivity analysis`,
          exact: true,
        })
        .click();
      await until(
        async () =>
          await page.evaluate(
            (id) => document.activeElement?.dataset.experimentId === id,
            secondExperiment.id,
          ),
      );
      assert.equal((await head()).id, record.id);
      await page.screenshot({
        path: resolve(output, "section-tree-desktop.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "existing experiments can support multiple sections without duplicate records",
    async () => {
      await section("2. Methods").click();
      await page
        .getByRole("button", { name: "Link experiments", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Link experiments",
        exact: true,
      });
      await dialog
        .getByLabel(`Experiment ${firstExperiment.number}: Primary result`, {
          exact: true,
        })
        .check();
      await dialog
        .getByRole("button", { name: "Save experiment links", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      const record = await head();
      assert.deepEqual(record.state.experiments[firstExperiment.id].tab_ids, [
        resultsId,
        methodsId,
      ]);
      assert.ok(
        !record.state.experiments[secondExperiment.id].tab_ids.includes(
          methodsId,
        ),
      );
      await page
        .locator(`[data-experiment-id="${firstExperiment.id}"]`)
        .waitFor();
      assert.equal(
        await page
          .locator(`[data-experiment-id="${secondExperiment.id}"]`)
          .count(),
        0,
      );
    },
  );
  await check(
    "paper-section action opens the selected PDF page without changing branch or commit",
    async () => {
      await section("3. Results").click();
      const before = await head();
      await page
        .getByRole("button", { name: "Go to paper section", exact: true })
        .click();
      await page
        .locator(".pdf-tools")
        .getByText("2 / 2", { exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Return to current", exact: true })
          .count(),
        0,
      );
      assert.equal((await head()).id, before.id);
    },
  );
  await check(
    "changed manuscripts flag the link and retain its original paper destination",
    async () => {
      current = await upload("Revised");
      await refresh();
      await section("3. Results").click();
      await page.getByText(/Paper changed since this link was set/).waitFor();
      await page
        .getByRole("button", { name: "View linked paper version", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Return to current", exact: true })
        .waitFor();
      await page
        .locator(".pdf-tools")
        .getByText("2 / 2", { exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByLabel("Workspace revision", { exact: true })
          .inputValue(),
        (await head()).state.tabs[resultsId].paper_link.commit_id,
      );
      assert.equal((await head()).id, current.id);
      await page
        .getByRole("button", { name: "Return to current", exact: true })
        .click();
      await section("3. Results").click();
      await page
        .getByRole("button", { name: "Edit section", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Edit section",
        exact: true,
      });
      await dialog
        .getByRole("button", { name: "Use current paper", exact: true })
        .click();
      await dialog
        .getByLabel("Section title", { exact: true })
        .fill("3. Main results");
      await dialog
        .getByRole("button", { name: "Save section", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      assert.equal(
        (await head()).state.tabs[resultsId].paper_link.manuscript_sha256,
        current.state.manuscript.sha256,
      );
      await page
        .getByRole("button", { name: "Go to paper section", exact: true })
        .waitFor();
    },
  );
  await check(
    "reordering and removing sections preserve evidence, comments and historical layout",
    async () => {
      await section("2. Methods").click();
      await page
        .getByRole("button", { name: "Move section up", exact: true })
        .click();
      await until(
        async () => (await head()).state.tabs[methodsId].position === 0,
      );
      await section("3. Main results").click();
      beforeRemoval = await head();
      await api(context, path + "discussions/", "POST", {
        branch,
        commit_id: beforeRemoval.id,
        command: {
          type: "comment",
          target: { kind: "tab", id: resultsId },
          body: "Retain this section discussion",
        },
      });
      await refresh();
      await page
        .getByRole("button", { name: "Remove section", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Remove section",
        exact: true,
      });
      await dialog
        .getByLabel("Commit comment", { exact: true })
        .fill("Reorganize without deleting evidence");
      await dialog
        .getByRole("button", { name: "Remove section", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      await page
        .getByRole("heading", { name: "Evidence & experiments", exact: true })
        .waitFor();
      assert.equal(await section("3. Main results").count(), 0);
      assert.deepEqual(
        (await head()).state.experiments,
        beforeRemoval.state.experiments,
      );
      await nav.getByRole("button", { name: /Unassigned experiments/ }).click();
      await nav
        .getByRole("button", {
          name: `Experiment ${secondExperiment.number}: Sensitivity analysis`,
          exact: true,
        })
        .waitFor();
      await page.getByText("Removed sections", { exact: true }).click();
      await page
        .locator(".removed-sections")
        .getByRole("button", { name: "3. Main results", exact: true })
        .click();
      await page
        .getByText("Retain this section discussion", { exact: true })
        .waitFor();
      await page
        .getByText(/This section was removed from navigation/)
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Edit section", exact: true })
          .count(),
        0,
      );
      await page
        .getByLabel("Workspace revision", { exact: true })
        .selectOption(beforeRemoval.id);
      await section("3. Main results").waitFor();
      assert.equal(
        await page
          .locator(`[data-experiment-id="${secondExperiment.id}"]`)
          .count(),
        1,
      );
      await page
        .getByRole("button", { name: "Return to current", exact: true })
        .click();
    },
  );
  await check("tree and paper link controls fit mobile dark mode", async () => {
    await api(context, "account/preferences/", "PATCH", { darkMode: true });
    await page.reload();
    await page
      .getByLabel("Workspace branch", { exact: true })
      .selectOption(branch);
    await section("2. Methods").click();
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    await page.screenshot({
      path: resolve(output, "section-tree-mobile-dark.png"),
      fullPage: true,
    });
    await page
      .getByRole("button", { name: "Edit section", exact: true })
      .click();
    const dialog = page.getByRole("dialog", {
      name: "Edit section",
      exact: true,
    });
    await dialog
      .getByLabel("Link to a page in the paper", { exact: true })
      .check();
    await dialog.getByText(/current paper has 2 pages/).waitFor();
    await dialog.getByLabel("Paper PDF page", { exact: true }).fill("3");
    assert.equal(
      await dialog
        .getByLabel("Paper PDF page", { exact: true })
        .evaluate((e) => e.validity.valid),
      false,
    );
    await page.screenshot({
      path: resolve(output, "section-form-mobile-dark.png"),
      fullPage: true,
    });
  });
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "section-tree-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "section-tree-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "section-tree-failure.png"),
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
