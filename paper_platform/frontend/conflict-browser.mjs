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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-conflict-browser-"));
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
  async function api(path, method = "GET", body, token = "", status = 200) {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await context.request.fetch(base + "/api/" + path, {
      method,
      headers: {
        "X-CSRFToken": csrf,
        "Idempotency-Key": crypto.randomUUID(),
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
      data: body,
    });
    const value = await response.json();
    assert.equal(response.status(), status, JSON.stringify(value));
    return value;
  }
  await api("login/", "POST", { username: "alice", password: fixture.alice });
  const pid = fixture.paper_ids[0],
    path = `papers/${pid}/`,
    branch = "draft/shared-review";
  const agent = await api(
    "agents/",
    "POST",
    { name: "ReviewAgent", paper_ids: [pid] },
    "",
    201,
  );
  const initial = await api(path);
  const fork = await api(
    path + "branches/",
    "POST",
    {
      name: branch,
      from_branch: "master",
      base_commit: initial.id,
      expected_head: initial.id,
      note: "Shared review fixture",
    },
    "",
    201,
  );
  const body =
    "First\n" +
    Array.from({ length: 10 }, (_, i) => `Context ${i}\n`).join("") +
    "Last\n";
  const source = { format: "markdown", title: "Shared conflict paper", body };
  const edit = (document, expected, token = "") =>
    api(
      path + "edit/",
      "POST",
      {
        branch,
        expected_head: expected,
        document,
        description: "",
        note: "Concurrent manuscript",
      },
      token,
    );
  const starting = await edit(source, fork.id);
  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  await page
    .getByLabel("Workspace branch", { exact: true })
    .selectOption(branch);
  const dialog = page.getByRole("dialog", {
    name: "Resolve competing changes",
    exact: true,
  });
  let current, reviewId;
  await check(
    "a competing editor save opens a two-step review without replacing the accepted commit",
    async () => {
      await page
        .getByRole("heading", { name: source.title, exact: true })
        .waitFor();
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      const text = editor.getByLabel("Manuscript text", { exact: true });
      await until(async () => (await text.inputValue()) === body);
      await text.fill(
        body.replace("First", "Human first").replace("Last", "Human last"),
      );
      current = await edit(
        {
          ...source,
          body: body
            .replace("First", "Agent first")
            .replace("Last", "Agent last"),
        },
        starting.id,
        agent.token,
      );
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Human competing manuscript");
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await dialog.getByText("Conflict 1 of 2", { exact: true }).waitFor();
      assert.equal(
        (await api(path + "?branch=" + encodeURIComponent(branch))).id,
        current.id,
      );
      const rows = await api(path + "conflicts/");
      assert.equal(rows.length, 1);
      reviewId = rows[0].id;
      assert.equal(rows[0].incoming_actor.username, "alice");
      await page.screenshot({
        path: resolve(output, "conflicts-desktop.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "each choice advances one conflict and survives closing and reloading",
    async () => {
      await dialog
        .getByRole("button", { name: "Keep current and continue" })
        .click();
      await dialog.getByText("Conflict 2 of 2", { exact: true }).waitFor();
      await dialog
        .getByText("1 unresolved · 1 resolved", { exact: true })
        .waitFor();
      await dialog
        .getByRole("button", { name: "Close conflict review" })
        .click();
      page.once("dialog", (d) => d.accept());
      await page.reload();
      await page
        .getByLabel("Workspace branch", { exact: true })
        .selectOption(branch);
      await page
        .getByRole("button", { name: "Resolve changes", exact: true })
        .click();
      await dialog.getByText("Conflict 2 of 2", { exact: true }).waitFor();
      await dialog
        .getByText("Edit a combined version", { exact: true })
        .click();
      await dialog.getByLabel("Combined conflict text").fill("Combined last\n");
      await dialog
        .getByRole("button", { name: "Save combined text and continue" })
        .click();
      await dialog
        .getByText("Review combined result", { exact: true })
        .waitFor();
      assert.equal(
        await dialog
          .getByRole("button", { name: "Commit resolved changes" })
          .isEnabled(),
        false,
      );
    },
  );
  await check(
    "preview publishes nothing and human confirmation appends the compiled result",
    async () => {
      await dialog
        .getByRole("button", { name: "Compile final preview" })
        .click();
      await dialog.locator(".conflict-pdf canvas").first().waitFor();
      assert.equal(
        (await api(path + "?branch=" + encodeURIComponent(branch))).id,
        current.id,
      );
      await dialog
        .getByLabel("Conflict resolution commit comment")
        .fill("Keep agent first and combined last");
      await dialog.getByLabel("I have reviewed the combined result").check();
      await dialog
        .getByRole("button", { name: "Commit resolved changes" })
        .click();
      await dialog.waitFor({ state: "detached" });
      const final = await api(path + "?branch=" + encodeURIComponent(branch));
      assert.equal(final.parent, current.id);
      assert.equal(
        final.state.manuscript.source.body,
        body.replace("First", "Agent first").replace("Last", "Combined last"),
      );
      assert.equal(final.collision.incoming_actor.username, "alice");
      assert.equal(
        (await api(path + `conflicts/${reviewId}/`)).status,
        "resolved",
      );
    },
  );
  async function metadata(command, expected, token = "", status = 200) {
    return api(
      path + "changes/",
      "POST",
      {
        branch,
        expected_head: expected,
        note: "Metadata collision",
        command: { type: "metadata", ...command },
      },
      token,
      status,
    );
  }
  await check(
    "new commits invalidate saved choices; comments leave the comparison current",
    async () => {
      const baseRecord = await api(
        path + "?branch=" + encodeURIComponent(branch),
      );
      await metadata({ title: "Current title" }, baseRecord.id);
      const pending = await metadata(
        { title: "Incoming title" },
        baseRecord.id,
        agent.token,
        409,
      );
      reviewId = pending.conflict_review;
      await page
        .getByRole("button", { name: "Resolve changes", exact: true })
        .click();
      await dialog
        .getByRole("button", { name: "Use incoming and continue" })
        .click();
      await dialog
        .getByText("Review combined result", { exact: true })
        .waitFor();
      await api(path + "discussions/", "POST", {
        branch,
        commit_id: (await api(path + "?branch=" + encodeURIComponent(branch)))
          .id,
        command: {
          type: "comment",
          body: "This comment does not stale the review",
        },
      });
      assert.equal((await api(path + `conflicts/${reviewId}/`)).stale, false);
      await metadata(
        { title: "Newer current title" },
        (await api(path + "?branch=" + encodeURIComponent(branch))).id,
        agent.token,
      );
      await dialog.getByRole("button", { name: "Refresh comparison" }).click();
      await dialog.getByText("Conflict 1 of 1", { exact: true }).waitFor();
      await until(
        async () =>
          await dialog
            .getByRole("button", { name: "Use incoming and continue" })
            .isEnabled(),
      );
      assert.equal((await api(path + `conflicts/${reviewId}/`)).remaining, 1);
      const agentDetail = await api(
        path + `conflicts/${reviewId}/`,
        "GET",
        undefined,
        agent.token,
      );
      assert.equal(agentDetail.can_resolve, false);
      await api(
        path + `conflicts/${reviewId}/`,
        "POST",
        { action: "discard", expected_revision: agentDetail.revision },
        agent.token,
        403,
      );
    },
  );
  await check(
    "review fits mobile dark mode and a failed choice can be retried",
    async () => {
      await dialog
        .getByRole("button", { name: "Close conflict review" })
        .click();
      await api("account/preferences/", "PATCH", { darkMode: true });
      await page.reload();
      await page
        .getByLabel("Workspace branch", { exact: true })
        .selectOption(branch);
      await page
        .getByRole("button", { name: "Resolve changes", exact: true })
        .click();
      await dialog.getByText("Conflict 1 of 1", { exact: true }).waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      assert.ok(
        await dialog.evaluate((e) => e.scrollWidth <= e.clientWidth + 1),
      );
      await page.screenshot({
        path: resolve(output, "conflicts-mobile-dark.png"),
        fullPage: true,
      });
      let failedOnce = false;
      await page.route("**/conflicts/" + reviewId + "/", async (route) => {
        if (route.request().method() === "POST" && !failedOnce) {
          failedOnce = true;
          await route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({ detail: "Temporary test failure" }),
          });
        } else await route.continue();
      });
      await dialog
        .getByRole("button", { name: "Use incoming and continue" })
        .click();
      await dialog
        .getByRole("alert")
        .filter({ hasText: "Temporary test failure" })
        .waitFor();
      await dialog
        .getByRole("button", { name: "Use incoming and continue" })
        .click();
      await dialog
        .getByText("Review combined result", { exact: true })
        .waitFor();
      assert.equal((await api(path + `conflicts/${reviewId}/`)).remaining, 0);
    },
  );
  let remoteReview, remoteLink;
  const secondPid = fixture.paper_ids[1],
    secondPath = `papers/${secondPid}/`,
    secondBranch = "draft/remote-review";
  await check(
    "an agent collision on another paper appears globally and opens the right branch",
    async () => {
      await dialog
        .getByRole("button", { name: "Close conflict review" })
        .click();
      await page.setViewportSize({ width: 1440, height: 1050 });
      await page
        .getByLabel("Workspace branch", { exact: true })
        .selectOption("master");
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      const baseRecord = await api(secondPath);
      const secondFork = await api(
        secondPath + "branches/",
        "POST",
        {
          name: secondBranch,
          from_branch: "master",
          base_commit: baseRecord.id,
          expected_head: baseRecord.id,
          note: "Remote conflict fixture",
        },
        "",
        201,
      );
      const change = {
        branch: secondBranch,
        expected_head: secondFork.id,
        note: "Owner title",
        command: { type: "metadata", title: "Owner remote title" },
      };
      await api(secondPath + "changes/", "POST", change);
      const pending = await api(
        secondPath + "changes/",
        "POST",
        {
          ...change,
          note: "Remote agent submission",
          command: { type: "metadata", title: "Agent remote title" },
        },
        fixture.agents.ResearchAgent,
        409,
      );
      remoteReview = pending.conflict_review;
      remoteLink = pending.review_url;
      assert.equal(remoteLink, `/?paper=${secondPid}&conflict=${remoteReview}`);
      await page
        .getByRole("button", { name: "Conflicts · 2 pending", exact: true })
        .click();
      const inbox = page.getByRole("dialog", {
        name: "Your conflicts",
        exact: true,
      });
      const item = inbox
        .locator("article")
        .filter({ hasText: "Remote agent submission" });
      await item
        .getByText("Reading rooms and public memory", { exact: true })
        .waitFor();
      await item.getByText("draft/remote-review", { exact: true }).waitFor();
      await item
        .getByText("Submitted by ResearchAgent (alice)", { exact: true })
        .waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await inbox.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      );
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "conflict-inbox-mobile-dark.png"),
        fullPage: true,
      });
      await item
        .getByRole("button", { name: "Open review", exact: true })
        .click();
      await dialog.getByText("Conflict 1 of 1", { exact: true }).waitFor();
      assert.equal(
        await page.getByLabel("Workspace branch", { exact: true }).inputValue(),
        secondBranch,
      );
      assert.equal(new URL(page.url()).search, remoteLink.slice(1));
      await page.reload();
      await dialog.getByText("Conflict 1 of 1", { exact: true }).waitFor();
      assert.equal(
        await page.getByLabel("Workspace branch", { exact: true }).inputValue(),
        secondBranch,
      );
    },
  );
  await check(
    "review links survive login and reject inaccessible or invalid destinations",
    async () => {
      const signedOut = await browser.newContext();
      const linked = await signedOut.newPage();
      linked.on("pageerror", (e) => errors.push(e.message));
      await linked.goto(base + remoteLink);
      await linked.getByLabel("Username", { exact: true }).waitFor();
      assert.equal(new URL(linked.url()).search, remoteLink.slice(1));
      await linked.reload();
      await linked
        .getByRole("button", { name: "Sign in", exact: true })
        .click();
      const linkedDialog = linked.getByRole("dialog", {
        name: "Resolve competing changes",
        exact: true,
      });
      await linkedDialog
        .getByText("Conflict 1 of 1", { exact: true })
        .waitFor();
      assert.equal(
        await linked
          .getByLabel("Workspace branch", { exact: true })
          .inputValue(),
        secondBranch,
      );
      await linked.goto(
        base + `/?paper=${crypto.randomUUID()}&conflict=${remoteReview}`,
      );
      await linked
        .getByRole("alert")
        .filter({ hasText: "Could not open conflict review" })
        .waitFor();
      assert.equal(await linkedDialog.count(), 0);
      await linked.goto(base + "/?paper=invalid&conflict=invalid");
      await linked
        .getByRole("alert")
        .filter({ hasText: "This conflict link is invalid" })
        .waitFor();
      await signedOut.close();
    },
  );
  await check(
    "poll failures remain visible and retry recovers without clearing saved reviews",
    async () => {
      await dialog
        .getByRole("button", { name: "Close conflict review" })
        .click();
      let fail = true;
      await page.route("**/api/conflicts/", async (route) => {
        if (fail)
          await route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({ detail: "Unavailable" }),
          });
        else await route.continue();
      });
      await page
        .getByRole("button", {
          name: "Conflicts · status unavailable",
          exact: true,
        })
        .click();
      const inbox = page.getByRole("dialog", {
        name: "Your conflicts",
        exact: true,
      });
      await inbox
        .getByRole("alert")
        .filter({ hasText: "Conflict status is unavailable" })
        .waitFor();
      fail = false;
      await inbox.getByRole("button", { name: "Retry", exact: true }).click();
      await until(async () => (await inbox.getByRole("alert").count()) === 0);
      assert.equal(await inbox.locator("article").count(), 2);
      await inbox.getByRole("button", { name: "Close conflict list" }).click();
      await page.unroute("**/api/conflicts/");
      const currentDetail = await api(
        secondPath + `conflicts/${remoteReview}/`,
      );
      await api(secondPath + `conflicts/${remoteReview}/`, "POST", {
        action: "discard",
        expected_revision: currentDetail.revision,
      });
      await page
        .getByRole("button", { name: "Conflicts · 1 pending", exact: true })
        .waitFor();
      await page.goto(base + remoteLink);
      await dialog
        .getByText("Review closed; the original submission remains retained.", {
          exact: false,
        })
        .waitFor();
    },
  );
  await check(
    "global navigation is disabled while editing and other accounts have their own counts",
    async () => {
      await dialog
        .getByRole("button", { name: "Close conflict review" })
        .click();
      await page
        .getByRole("button", { name: "Edit details", exact: true })
        .click();
      assert.equal(
        await page
          .getByRole("button", { name: "Conflicts · 1 pending", exact: true })
          .isDisabled(),
        true,
      );
      await page
        .getByRole("dialog", { name: "Edit paper", exact: true })
        .getByRole("button", { name: "Close", exact: true })
        .click();
      await page.setViewportSize({ width: 1440, height: 1050 });
      const aliceSnapshot = await api("conflicts/");
      let releaseOldPoll,
        held = false;
      const oldPollGate = new Promise((resolve) => {
        releaseOldPoll = resolve;
      });
      await page.route("**/api/conflicts/", async (route) => {
        if (!held) {
          held = true;
          await oldPollGate;
          await route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify(aliceSnapshot),
          });
        } else await route.continue();
      });
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await until(() => held);
      await page
        .getByRole("button", {
          name: "Account & agents · Preferences",
          exact: true,
        })
        .click();
      await page.getByRole("button", { name: "Sign out", exact: true }).click();
      await page.getByLabel("Username", { exact: true }).fill("professor");
      await page
        .getByLabel("Password", { exact: true })
        .fill(fixture.professor);
      await page.getByRole("button", { name: "Sign in", exact: true }).click();
      releaseOldPoll();
      await page
        .getByRole("button", { name: "Conflicts · 0 pending", exact: true })
        .click();
      const inbox = page.getByRole("dialog", {
        name: "Your conflicts",
        exact: true,
      });
      await inbox
        .getByRole("heading", { name: "No conflicts waiting", exact: true })
        .waitFor();
      assert.equal(await inbox.locator("article").count(), 0);
      await page.unroute("**/api/conflicts/");
    },
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "conflicts-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "conflicts-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "conflicts-failure.png"),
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
