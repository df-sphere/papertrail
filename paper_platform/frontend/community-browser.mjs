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
import { generalPendingChecks } from "./general-pending-browser.mjs";

const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-community-browser-"));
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
  async function api(path, method = "GET", body, status = 200, token = "") {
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
  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  const pid = fixture.paper_ids[0];
  await page.locator("#paper-switch").selectOption(pid);
  await until(
    async () => (await page.locator("#paper-switch").inputValue()) === pid,
  );
  const nav = (name) =>
    page
      .locator(".sidebar nav")
      .getByRole("button", { name: new RegExp("^" + name) });
  const before = (await api(`papers/${pid}/branches/`)).map((b) => [
    b.name,
    b.head,
  ]);
  const self = (await api(`papers/${pid}/participants/`)).find(
    (p) => p.username === "alice" && p.kind === "user",
  );
  let room, thread;
  await check(
    "any participant creates a paper room and posts an addressed conversation",
    async () => {
      await nav("General").click();
      await page
        .getByLabel("Room title", { exact: true })
        .fill("Research planning");
      await page
        .getByRole("button", { name: "Create room", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "Research planning", exact: true })
        .waitFor();
      await page
        .getByLabel("Start a conversation", { exact: true })
        .fill("Please check the plotted uncertainty.");
      await page.getByLabel("Conversation recipient").selectOption(self.id);
      await page
        .getByRole("button", { name: "Post message", exact: true })
        .click();
      await page
        .locator(".room-message")
        .getByText("Please check the plotted uncertainty.", { exact: true })
        .waitFor();
      assert.match(
        await page.locator(".room-message strong").innerText(),
        /^alice → /,
      );
      room = (await api(`papers/${pid}/rooms/`)).items[0];
      thread = (await api(`papers/${pid}/rooms/${room.id}/threads/`)).items[0];
      assert.equal(
        await page.getByLabel("Workspace branch").isVisible(),
        false,
      );
    },
  );
  await check(
    "personal Pending opens addressed room and resolution collapses the conversation",
    async () => {
      await nav("Pending").click();
      const card = page
        .locator(".action-item")
        .filter({ hasText: "Please check the plotted uncertainty." });
      await card.getByRole("button", { name: "Open discussion" }).click();
      await page.getByRole("button", { name: "Reply", exact: true }).click();
      await page
        .getByLabel("Your reply", { exact: true })
        .fill("Checked both runs.");
      await page
        .getByRole("button", { name: "Post reply", exact: true })
        .click();
      await page
        .locator(".room-message")
        .getByText("Checked both runs.", { exact: true })
        .waitFor();
      await page.getByRole("button", { name: "Resolve", exact: true }).click();
      await page
        .getByRole("button", { name: "Expand conversation", exact: true })
        .waitFor();
      assert.equal(await page.locator(".room-message").count(), 0);
      await page
        .getByRole("button", { name: "Expand conversation", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Collapse conversation", exact: true })
        .click();
      assert.equal(await page.locator(".room-message").count(), 0);
      await nav("Pending").click();
      await page
        .getByRole("button", { name: "Add reminder", exact: true })
        .waitFor();
      assert.equal(
        await page
          .locator(".action-item")
          .filter({ hasText: "Please check the plotted uncertainty." })
          .count(),
        0,
      );
    },
  );
  await check(
    "personal reminders persist, can be edited and completed without content commits",
    async () => {
      await page
        .getByRole("button", { name: "Add reminder", exact: true })
        .click();
      await page.getByLabel("Reminder title").fill("Review appendix");
      await page
        .getByLabel("Reminder notes")
        .fill("Include the second baseline.");
      await page
        .getByRole("button", { name: "Save reminder", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "Review appendix", exact: true })
        .waitFor();
      await page.reload();
      await nav("Pending").click();
      await page
        .getByRole("heading", { name: "Review appendix", exact: true })
        .waitFor();
      const card = page
        .locator(".action-item")
        .filter({ hasText: "Review appendix" });
      await card.getByRole("button", { name: "Edit reminder" }).click();
      await page.getByLabel("Reminder notes").fill("Both baselines checked.");
      await page
        .getByRole("button", { name: "Save reminder", exact: true })
        .click();
      await card
        .getByText("Both baselines checked.", { exact: true })
        .waitFor();
      await card
        .getByLabel("Reminder status: Review appendix")
        .selectOption("done");
      await until(async () => (await card.count()) === 0);
      await page.getByLabel("Show completed reminders").check();
      await card
        .getByRole("heading", { name: "Review appendix", exact: true })
        .waitFor();
      assert.deepEqual(
        (await api(`papers/${pid}/branches/`)).map((b) => [b.name, b.head]),
        before,
      );
      assert.equal(await page.getByLabel("View Pending for").count(), 0);
    },
  );
  await check(
    "Pending opens paper comments even with comments hidden in preferences",
    async () => {
      await api("account/preferences/", "PATCH", { showPaperComments: false });
      const record = await api(`papers/${pid}/`);
      await api(`papers/${pid}/discussions/`, "POST", {
        branch: "master",
        commit_id: record.id,
        command: {
          type: "comment",
          body: "Please review this exact paper.",
          recipient: { kind: "user", id: self.id },
        },
      });
      await page.reload();
      await nav("Pending").click();
      await page
        .locator(".action-item")
        .filter({ hasText: "Please review this exact paper." })
        .getByRole("button", { name: "Open discussion" })
        .click();
      await page
        .locator(".thread")
        .filter({ hasText: "Please review this exact paper." })
        .waitFor();
      assert.equal(
        (await api("account/preferences/")).showPaperComments,
        false,
      );
    },
  );
  await generalPendingChecks({
    page,
    nav,
    api,
    browser,
    context,
    base,
    fixture,
    pid,
    room,
    before,
    output,
    check,
    until,
    errors,
  });
  await check("rooms stay scoped when switching papers", async () => {
    await page.locator("#paper-switch").selectOption(fixture.paper_ids[1]);
    await nav("General").click();
    await page
      .getByText("Create the first room to start a conversation.", {
        exact: true,
      })
      .waitFor();
    assert.equal(
      await page
        .getByRole("heading", { name: "Research planning", exact: true })
        .count(),
      0,
    );
    await page.locator("#paper-switch").selectOption(pid);
    await nav("General").click();
    await page
      .getByRole("heading", { name: "Research planning", exact: true })
      .waitFor();
  });
  await check(
    "root can inspect another user’s actions without editing their reminders",
    async () => {
      await api("logout/", "POST", {});
      await api("login/", "POST", { username: "root", password: fixture.root });
      await page.reload();
      await page.locator("#paper-switch").selectOption(pid);
      await nav("Pending").click();
      await page
        .getByLabel("View Pending for")
        .selectOption(self.id.split(":")[1]);
      await page.getByLabel("Show completed reminders").check();
      const card = page
        .locator(".action-item")
        .filter({ hasText: "Review appendix" });
      await card
        .getByRole("heading", { name: "Review appendix", exact: true })
        .waitFor();
      assert.equal(
        await card.getByRole("button", { name: "Edit reminder" }).count(),
        0,
      );
      assert.equal(
        await card.getByLabel("Reminder status: Review appendix").isDisabled(),
        true,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "Add reminder", exact: true })
          .count(),
        0,
      );
    },
  );
  await check(
    "retained merge actions open the selected review directly",
    async () => {
      const record = await api(`papers/${pid}/`);
      const fork = await api(
        `papers/${pid}/branches/`,
        "POST",
        {
          name: "root/browser-review",
          from_branch: "master",
          base_commit: record.id,
          expected_head: record.id,
          note: "Browser review",
        },
        201,
      );
      const review = await api(
        `papers/${pid}/merges/`,
        "POST",
        {
          source_branch: "root/browser-review",
          target_branch: "master",
          source_head: fork.id,
          target_head: record.id,
          note: "Retained browser merge",
        },
        201,
      );
      await page.reload();
      await nav("Pending").click();
      await page
        .locator(".action-item")
        .filter({ hasText: "Retained browser merge" })
        .getByRole("button", { name: "Open retained merge review" })
        .click();
      await until(
        async () =>
          (await page.locator(".proposal-item.selected").count()) === 1,
      );
      assert.match(
        await page.locator(".proposal-item.selected").innerText(),
        /root\/browser-review/,
      );
    },
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "community-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "community-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "community-failure.png"),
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
