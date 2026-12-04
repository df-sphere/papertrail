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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-account-browser-"));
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
    [
      "-m",
      "uvicorn",
      "config.asgi:application",
      "--host",
      "127.0.0.1",
      "--port",
      String(port),
      "--no-access-log",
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
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1050 },
    permissions: ["clipboard-read", "clipboard-write"],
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
  const account = page.getByRole("dialog", {
    name: "Account & agents",
    exact: true,
  });
  async function openAccount() {
    await page
      .getByRole("button", {
        name: "Account & agents · Preferences",
        exact: true,
      })
      .click();
    await account.waitFor();
    await account
      .getByRole("tab", {
        name: (await account
          .getByText("Root administrator", { exact: true })
          .count())
          ? "People"
          : "Agents",
        exact: true,
      })
      .click();
  }
  async function login(username, password) {
    await page.getByLabel("Username", { exact: true }).fill(username);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page
      .getByRole("button", {
        name: "Account & agents · Preferences",
        exact: true,
      })
      .waitFor();
  }
  const pid = fixture.paper_ids[0];
  let permanentToken, permanentId;
  await check(
    "users create owned non-expiring tokens with working scope and recipient visibility",
    async () => {
      await openAccount();
      await account.getByText("Standard user", { exact: true }).waitFor();
      const connection = account.getByRole("region", {
        name: "Remote MCP connection",
      });
      assert.equal(
        await connection
          .getByLabel("MCP endpoint", { exact: true })
          .inputValue(),
        base + "/mcp",
      );
      await connection.getByRole("button", { name: "Copy MCP URL" }).click();
      assert.equal(
        await page.evaluate(() => navigator.clipboard.readText()),
        base + "/mcp",
      );
      assert.equal((await api("schema/?mcp=1")).url, base + "/mcp");
      assert.equal(
        (await context.request.post(base + "/mcp", { data: {} })).status(),
        401,
      );
      assert.equal(
        await account
          .getByRole("heading", { name: "Add a collaborator", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await account
          .getByRole("heading", { name: "Users", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await account
          .getByLabel("Token expiration", { exact: true })
          .inputValue(),
        "30",
      );
      await account
        .getByLabel("New agent for the selected paper", { exact: true })
        .fill("Permanent helper");
      await account
        .getByLabel("Token expiration", { exact: true })
        .selectOption("never");
      await account
        .getByRole("button", { name: "Create scoped token", exact: true })
        .click();
      await until(async () =>
        Boolean(
          await account
            .getByLabel("New agent token", { exact: true })
            .inputValue()
            .catch(() => ""),
        ),
      );
      permanentToken = await account
        .getByLabel("New agent token", { exact: true })
        .inputValue();
      const row = account
        .locator(".agent-row")
        .filter({ hasText: "Permanent helper" });
      await row.getByText("Never expires", { exact: true }).waitFor();
      const metadata = (await api("agents/")).find(
        (a) => a.name === "Permanent helper",
      );
      permanentId = metadata.id;
      assert.equal(metadata.expires_at, null);
      assert.equal(
        (await api("papers/", "GET", undefined, 200, permanentToken)).length,
        1,
      );
      assert.ok(
        (await api(`papers/${pid}/participants/`)).some(
          (r) => r.id === "agent:" + permanentId,
        ),
      );
      await api(
        "users/",
        "POST",
        { username: "forbidden", password: "unusable-strong-pass-942" },
        403,
      );
    },
  );
  await check(
    "only the latest three revoked tokens remain visible and old credentials stay revoked",
    async () => {
      await account
        .getByLabel("Token expiration", { exact: true })
        .selectOption("30");
      let oldToken;
      for (let i = 0; i < 5; i++) {
        await account
          .getByLabel("New agent for the selected paper", { exact: true })
          .fill("Temporary helper " + i);
        await account
          .getByRole("button", { name: "Create scoped token", exact: true })
          .click();
        const row = account
          .locator(".agent-row")
          .filter({ hasText: "Temporary helper " + i });
        await row.getByText(/^Expires /).waitFor();
        if (i === 0)
          oldToken = await account
            .getByLabel("New agent token", { exact: true })
            .inputValue();
        await row.getByRole("button", { name: "Revoke", exact: true }).click();
        await account.getByRole("tab", { name: "Agents", exact: true }).click();
        await row.getByText(/^Revoked /).waitFor();
      }
      assert.equal(
        await account
          .locator(".agent-row")
          .filter({ hasText: "Temporary helper 0" })
          .count(),
        0,
      );
      assert.equal(
        await account
          .locator(".agent-row")
          .filter({ hasText: "Temporary helper 1" })
          .count(),
        0,
      );
      assert.equal(
        await account
          .locator(".agent-row")
          .filter({ hasText: "Revoked" })
          .count(),
        3,
      );
      await api("papers/", "GET", undefined, 401, oldToken);
      await account.getByRole("button", { name: "Close", exact: true }).click();
      await page.reload();
      await openAccount();
      assert.equal(
        await account.getByLabel("New agent token", { exact: true }).count(),
        0,
      );
      await account
        .locator(".agent-row")
        .filter({ hasText: "Permanent helper" })
        .getByText("Never expires", { exact: true })
        .waitFor();
      assert.equal(
        await account
          .locator(".agent-row")
          .filter({ hasText: "Revoked" })
          .count(),
        3,
      );
    },
  );
  const newPassword = "new-user-test-password-984";
  await check(
    "only root sees user creation and validated accounts can be assigned paper access",
    async () => {
      await account
        .getByRole("button", { name: "Sign out", exact: true })
        .click();
      await login("root", fixture.root);
      await page.locator("#paper-switch").selectOption(pid);
      await openAccount();
      await account.getByText("Root administrator", { exact: true }).waitFor();
      await account
        .getByRole("heading", { name: "Add a collaborator", exact: true })
        .waitFor();
      const users = account.getByRole("region", { name: "Users", exact: true });
      const originalProfile = (await api("session/")).user;
      assert.equal(
        await account.getByLabel("Display name", { exact: true }).inputValue(),
        originalProfile.name,
      );
      const collaborators = account.getByRole("region", {
        name: "Add a collaborator",
        exact: true,
      });
      const memberList = collaborators.getByRole("list", {
        name: "Users on this paper",
        exact: true,
      });
      await until(
        async () =>
          !(await collaborators
            .getByLabel("User to add", { exact: true })
            .isDisabled()),
      );
      const directory = await api("users/");
      assert.equal(
        (await collaborators
          .locator("select option[value]:not([value=''])")
          .count()) - 2,
        directory.length,
      );
      assert.ok(
        await collaborators.locator('option[value="root"]').isDisabled(),
      );
      const originalMembers = await memberList.getByRole("listitem").count();
      const originalHeads = (await api(`papers/${pid}/branches/`)).map((b) => [
        b.name,
        b.head,
      ]);
      await users.getByLabel("New username", { exact: true }).fill("alice");
      await users
        .getByLabel("Initial password", { exact: true })
        .fill(newPassword);
      await users
        .getByRole("button", { name: "Create user", exact: true })
        .click();
      await users.getByRole("alert").waitFor();
      await users
        .getByLabel("New username", { exact: true })
        .fill("new-researcher");
      await users
        .getByLabel("Display name (optional)", { exact: true })
        .fill("New Researcher");
      await users
        .getByRole("button", { name: "Create user", exact: true })
        .click();
      await users
        .getByRole("status")
        .filter({ hasText: "Created new-researcher" })
        .waitFor();
      assert.equal(
        await account.getByLabel("Display name", { exact: true }).inputValue(),
        originalProfile.name,
      );
      assert.deepEqual((await api("session/")).user, originalProfile);
      assert.equal(
        await users
          .getByLabel("Initial password", { exact: true })
          .inputValue(),
        "",
      );
      await until(
        async () =>
          (await account
            .getByLabel("User to add", { exact: true })
            .inputValue()) === "new-researcher",
      );
      assert.equal(
        await memberList.getByRole("listitem").count(),
        originalMembers,
      );
      const memberRoute = `**/api/papers/${pid}/members/`;
      await page.route(memberRoute, (route) =>
        route.request().method() === "POST"
          ? route.fulfill({
              status: 400,
              contentType: "application/json",
              body: JSON.stringify({
                detail: "Cannot grant this access right now.",
              }),
            })
          : route.continue(),
      );
      await collaborators
        .getByRole("button", { name: "Add to paper", exact: true })
        .click();
      await collaborators
        .getByRole("alert")
        .filter({ hasText: "Cannot grant this access right now." })
        .waitFor();
      assert.equal(
        await memberList.getByRole("listitem").count(),
        originalMembers,
      );
      assert.equal(
        await collaborators
          .getByLabel("User to add", { exact: true })
          .inputValue(),
        "new-researcher",
      );
      await page.unroute(memberRoute);
      let writes = 0,
        release;
      const gate = new Promise((resolve) => {
        release = resolve;
      });
      await page.route(memberRoute, async (route) => {
        if (route.request().method() !== "POST") return route.continue();
        writes++;
        await gate;
        await route.continue();
      });
      await collaborators
        .getByRole("button", { name: "Add to paper", exact: true })
        .click();
      await until(async () => writes === 1);
      assert.ok(
        await collaborators
          .getByRole("button", { name: "Saving access…", exact: true })
          .isDisabled(),
      );
      await collaborators.locator("form").dispatchEvent("submit");
      assert.equal(writes, 1);
      release();
      await account
        .getByRole("status")
        .filter({ hasText: "new-researcher added with editor access" })
        .waitFor();
      await page.unroute(memberRoute);
      assert.equal(writes, 1);
      assert.equal(
        await memberList.getByRole("listitem").count(),
        originalMembers + 1,
      );
      await memberList
        .getByRole("listitem")
        .filter({ hasText: "@new-researcher" })
        .getByText("editor", { exact: true })
        .waitFor();
      assert.deepEqual(
        (await api(`papers/${pid}/branches/`)).map((b) => [b.name, b.head]),
        originalHeads,
      );
      await collaborators.scrollIntoViewIfNeeded();
      const feedback = await collaborators.getByRole("status").boundingBox();
      assert.ok(
        feedback && feedback.y >= 0 && feedback.y + feedback.height <= 1050,
        "save feedback remains in view beside the form",
      );
      await collaborators.screenshot({
        path: resolve(output, "collaborators-added.png"),
      });
      await account
        .getByRole("tab", { name: "Appearance", exact: true })
        .click();
      await account.getByLabel("Theme", { exact: true }).selectOption("dark");
      await account.getByRole("tab", { name: "People", exact: true }).click();
      await until(async () => (await api("account/preferences/")).darkMode);
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await account.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      );
      await users.scrollIntoViewIfNeeded();
      await page.screenshot({
        path: resolve(output, "account-controls-mobile-dark.png"),
        fullPage: true,
      });
      await page.setViewportSize({ width: 1440, height: 1050 });
    },
  );
  await check(
    "collaborator roles, directory retries and membership lists refresh without page reload",
    async () => {
      const collaborators = account.getByRole("region", {
        name: "Add a collaborator",
        exact: true,
      });
      const members = collaborators.getByRole("list", {
        name: "Users on this paper",
        exact: true,
      });
      await collaborators
        .getByLabel("User to add", { exact: true })
        .selectOption("new-researcher");
      assert.ok(
        await collaborators
          .getByRole("button", { name: "Update role", exact: true })
          .isDisabled(),
      );
      await collaborators
        .getByLabel("Collaborator role", { exact: true })
        .selectOption("reviewer");
      await collaborators
        .getByRole("button", { name: "Update role", exact: true })
        .click();
      await collaborators
        .getByRole("status")
        .filter({ hasText: "new-researcher now has reviewer access" })
        .waitFor();
      await members
        .getByRole("listitem")
        .filter({ hasText: "@new-researcher" })
        .getByText("reviewer", { exact: true })
        .waitFor();
      await page.route("**/api/users/", (route) =>
        route.fulfill({
          status: 503,
          contentType: "application/json",
          body: JSON.stringify({
            detail: "Directory temporarily unavailable.",
          }),
        }),
      );
      await collaborators
        .getByRole("button", { name: "Refresh users", exact: true })
        .click();
      await collaborators
        .getByRole("alert")
        .filter({ hasText: "Directory temporarily unavailable" })
        .waitFor();
      assert.ok(
        await collaborators
          .getByLabel("User to add", { exact: true })
          .isDisabled(),
      );
      await page.unroute("**/api/users/");
      await collaborators
        .getByRole("button", { name: "Refresh users", exact: true })
        .click();
      await until(
        async () =>
          !(await collaborators
            .getByLabel("User to add", { exact: true })
            .isDisabled()),
      );
      assert.equal(await collaborators.getByRole("alert").count(), 0);
      await collaborators
        .getByLabel("Collaborator role", { exact: true })
        .selectOption("editor");
      await collaborators
        .getByRole("button", { name: "Update role", exact: true })
        .click();
      await collaborators
        .getByRole("status")
        .filter({ hasText: "new-researcher now has editor access" })
        .waitFor();
      await account.getByRole("button", { name: "Close", exact: true }).click();
      await api(
        `papers/${pid}/rooms/`,
        "POST",
        {
          title: "Collaborator recipient check",
          description: "Check collaborator invitations",
        },
        201,
      );
      await page
        .locator(".sidebar nav")
        .getByRole("button", { name: /^Chat(?:\s|$)/ })
        .click();
      await page
        .locator(".chat-room-entry")
        .filter({ hasText: "Collaborator recipient check" })
        .click();
      await page.getByRole("button", { name: /^Members \(/ }).click();
      const recipient = page.getByLabel("Add a collaborator", { exact: true });
      await recipient.waitFor();
      await until(async () =>
        (await recipient.locator("option").allTextContents()).some((text) =>
          text.includes("new-researcher"),
        ),
      );
      await openAccount();
      await account
        .getByRole("list", { name: "Users on this paper", exact: true })
        .getByRole("listitem")
        .filter({ hasText: "@new-researcher" })
        .getByText("editor", { exact: true })
        .waitFor();
    },
  );
  await check(
    "new human accounts can sign in and manage their own agents without acquiring root powers",
    async () => {
      await account
        .getByRole("button", { name: "Sign out", exact: true })
        .click();
      await login("new-researcher", newPassword);
      await openAccount();
      assert.equal(
        await account
          .getByRole("heading", { name: "Users", exact: true })
          .count(),
        0,
      );
      assert.equal(await account.locator(".agent-row").count(), 0);
      await account
        .getByLabel("New agent for the selected paper", { exact: true })
        .fill("Personal helper");
      await account
        .getByRole("button", { name: "Create scoped token", exact: true })
        .click();
      await account
        .locator(".agent-row")
        .filter({ hasText: "Personal helper" })
        .waitFor();
      assert.equal((await api("agents/")).length, 1);
      await api(`agents/${permanentId}/revoke/`, "POST", {}, 404);
      await api(
        "users/",
        "POST",
        { username: "forbidden", password: newPassword },
        403,
      );
      await account.getByRole("button", { name: "Close", exact: true }).click();
    },
  );
  await check(
    "selected commit checkout opens its exact paper, experiments and tabs without advancing branches",
    async () => {
      const path = `papers/${pid}/`,
        branch = "draft/checkout";
      const initial = await api(path);
      let head = await api(
        path + "branches/",
        "POST",
        {
          name: branch,
          from_branch: "master",
          base_commit: initial.id,
          expected_head: initial.id,
          note: "Checkout fixture",
        },
        201,
      );
      async function change(command, note) {
        head = await api(path + "changes/", "POST", {
          branch,
          expected_head: head.id,
          note,
          command,
        });
        return head;
      }
      await change(
        { type: "metadata", title: "Snapshot title" },
        "Saved paper title",
      );
      const old = await change(
        { type: "tab", title: "Saved section" },
        "Saved section to check out",
      );
      await change({ type: "tab", title: "Later section" }, "Later tab");
      await change(
        {
          type: "experiment",
          title: "Later experiment",
          question: "Only in newer state",
        },
        "Later experiment",
      );
      await change(
        { type: "metadata", title: "Later title" },
        "Later paper title",
      );
      await page.reload();
      await page
        .getByLabel("Workspace branch", { exact: true })
        .selectOption(branch);
      await page.getByRole("button", { name: "History", exact: true }).click();
      await page
        .locator(".graph-row")
        .filter({ hasText: "Saved section to check out" })
        .click();
      await page
        .locator(".history-checkout")
        .getByText("Selected commit · " + old.id.slice(0, 8), { exact: true })
        .waitFor();
      await page
        .getByRole("button", { name: "Check out this commit", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "Snapshot title", exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByLabel("Workspace revision", { exact: true })
          .inputValue(),
        old.id,
      );
      await page
        .getByText(
          "Viewing historical paper content. You can comment on this revision.",
          { exact: false },
        )
        .waitFor();
      await page
        .getByRole("button", { name: "Saved section", exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Later section", exact: true })
          .count(),
        0,
      );
      await page
        .getByRole("button", { name: "Branch from this revision", exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Edit details", exact: true })
          .count(),
        0,
      );
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      await page
        .getByRole("heading", {
          name: "Illustrative shade survey",
          exact: true,
        })
        .waitFor();
      assert.equal(
        await page
          .getByRole("heading", { name: "Later experiment", exact: true })
          .count(),
        0,
      );
      assert.equal(
        (await api(path + "?branch=" + encodeURIComponent(branch))).id,
        head.id,
      );
      await page
        .getByRole("button", { name: "Return to current", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "Later title", exact: true })
        .waitFor();
      await page
        .getByRole("heading", { name: "Later experiment", exact: true })
        .waitFor();
      await page.getByRole("button", { name: "History", exact: true }).click();
      await page.setViewportSize({ width: 390, height: 844 });
      await page.locator(".history-checkout").waitFor();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "checkout-mobile.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "password changes immediately refresh revocations and invalidate non-expiring tokens",
    async () => {
      await page.setViewportSize({ width: 1440, height: 1050 });
      await openAccount();
      await account
        .getByLabel("New agent for the selected paper", { exact: true })
        .fill("Long-running helper");
      await account
        .getByLabel("Token expiration", { exact: true })
        .selectOption("never");
      await account
        .getByRole("button", { name: "Create scoped token", exact: true })
        .click();
      const row = account
        .locator(".agent-row")
        .filter({ hasText: "Long-running helper" });
      await row.getByText("Never expires", { exact: true }).waitFor();
      const credential = await account
        .getByLabel("New agent token", { exact: true })
        .inputValue();
      await account.getByRole("tab", { name: "Profile", exact: true }).click();
      await account
        .getByLabel("Current password", { exact: true })
        .fill(newPassword);
      const replacement = "changed-user-password-753";
      await account
        .getByLabel("New password (optional)", { exact: true })
        .fill(replacement);
      await account
        .getByRole("button", { name: "Update account", exact: true })
        .click();
      await account
        .getByRole("status")
        .filter({ hasText: "Account updated" })
        .waitFor();
      await account.getByRole("tab", { name: "Agents", exact: true }).click();
      await row.getByText(/^Revoked /).waitFor();
      assert.equal(
        await account.getByLabel("New agent token", { exact: true }).count(),
        0,
      );
      await api("papers/", "GET", undefined, 401, credential);
      await api("papers/", "GET", undefined, 200, permanentToken);
      await account
        .getByRole("button", { name: "Sign out", exact: true })
        .click();
      await login("new-researcher", replacement);
    },
  );
  await check(
    "reviewer role hides content controls and preserves reading and discussion",
    async () => {
      await openAccount();
      await account
        .getByRole("button", { name: "Sign out", exact: true })
        .click();
      await login("root", fixture.root);
      await page.locator("#paper-switch").selectOption(pid);
      await openAccount();
      const collaborators = account.getByRole("region", {
        name: "Add a collaborator",
        exact: true,
      });
      await until(
        async () =>
          !(await collaborators
            .getByLabel("User to add", { exact: true })
            .isDisabled()),
      );
      await collaborators
        .getByLabel("User to add", { exact: true })
        .selectOption("new-researcher");
      await collaborators
        .getByLabel("Collaborator role", { exact: true })
        .selectOption("reviewer");
      await collaborators
        .getByRole("button", { name: "Update role", exact: true })
        .click();
      await collaborators
        .getByRole("status")
        .filter({ hasText: "now has reviewer" })
        .waitFor();
      await account
        .getByRole("button", { name: "Sign out", exact: true })
        .click();
      await login("new-researcher", "changed-user-password-753");
      await page
        .getByLabel("Workspace branch", { exact: true })
        .selectOption("draft/checkout");
      await page
        .getByRole("heading", { name: "Later title", exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Edit paper", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "Edit details", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "New branch", exact: true })
          .count(),
        0,
      );
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "Later experiment", exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "New experiment", exact: true })
          .count(),
        0,
      );
      await page.getByRole("button", { name: "Chat", exact: true }).click();
      await page
        .getByRole("button", { name: "New room", exact: true })
        .waitFor();
      await openAccount();
      await account
        .getByRole("button", { name: "Sign out", exact: true })
        .click();
      await login("root", fixture.root);
      await page.locator("#paper-switch").selectOption(pid);
      await openAccount();
    },
  );
  await check(
    "paper access removal confirms scope, handles failure, updates members and retains account",
    async () => {
      const collaborators = account.getByRole("region", {
        name: "Add a collaborator",
        exact: true,
      });
      const members = collaborators.getByRole("list", {
        name: "Users on this paper",
        exact: true,
      });
      const target = members
        .getByRole("listitem")
        .filter({ hasText: "@new-researcher" });
      const remove = target.getByRole("button", {
        name: "Remove from paper new-researcher",
        exact: true,
      });
      await until(async () => !(await remove.isDisabled()));
      const before = (await api(`papers/${pid}/branches/`)).map((b) => [
        b.name,
        b.head,
      ]);
      await remove.click();
      const confirmation = collaborators.getByRole("group", {
        name: "Remove new-researcher from paper",
        exact: true,
      });
      await confirmation
        .getByRole("button", { name: "Cancel", exact: true })
        .click();
      assert.equal(await target.count(), 1);
      await remove.click();
      const routePattern = `**/api/papers/${pid}/members/remove/`;
      await page.route(routePattern, (route) =>
        route.fulfill({
          status: 400,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Removal temporarily unavailable." }),
        }),
      );
      await confirmation
        .getByRole("button", { name: "Confirm remove from paper", exact: true })
        .click();
      await collaborators
        .getByRole("alert")
        .filter({ hasText: "Removal temporarily unavailable." })
        .waitFor();
      assert.equal(await target.count(), 1);
      await page.unroute(routePattern);
      await confirmation
        .getByRole("button", { name: "Confirm remove from paper", exact: true })
        .click();
      await collaborators
        .getByRole("status")
        .filter({ hasText: "no longer has access" })
        .waitFor();
      assert.equal(await target.count(), 0);
      assert.ok(
        (await api("users/")).some((u) => u.username === "new-researcher"),
      );
      assert.ok(
        !(await api(`papers/${pid}/participants/`)).some(
          (u) => u.username === "new-researcher",
        ),
      );
      assert.deepEqual(
        (await api(`papers/${pid}/branches/`)).map((b) => [b.name, b.head]),
        before,
      );
      await collaborators
        .getByLabel("User to add", { exact: true })
        .selectOption("new-researcher");
      await collaborators
        .getByLabel("Collaborator role", { exact: true })
        .selectOption("reviewer");
      await collaborators
        .getByRole("button", { name: "Add to paper", exact: true })
        .click();
      await collaborators
        .getByRole("status")
        .filter({ hasText: "added with reviewer" })
        .waitFor();
    },
  );
  await check(
    "site user removal protects root and refreshes paper menu, selector and saved profile",
    async () => {
      const users = account.getByRole("region", {
        name: "Active users",
        exact: true,
      });
      const rootRow = users.getByRole("listitem").filter({ hasText: "@root" });
      assert.equal(await rootRow.getByRole("button").count(), 0);
      const beforeProfile = (await api("session/")).user;
      const target = users
        .getByRole("listitem")
        .filter({ hasText: "@new-researcher" });
      await target
        .getByRole("button", {
          name: "Remove user new-researcher",
          exact: true,
        })
        .click();
      const confirm = users.getByRole("group", {
        name: "Remove user new-researcher",
        exact: true,
      });
      await confirm
        .getByRole("button", { name: "Cancel", exact: true })
        .click();
      assert.equal(await target.count(), 1);
      await target
        .getByRole("button", {
          name: "Remove user new-researcher",
          exact: true,
        })
        .click();
      await confirm
        .getByRole("button", { name: "Confirm remove user", exact: true })
        .click();
      await users
        .getByRole("status")
        .filter({ hasText: "new-researcher removed" })
        .waitFor();
      await until(
        async () =>
          (await account
            .getByRole("list", { name: "Users on this paper", exact: true })
            .getByRole("listitem")
            .filter({ hasText: "@new-researcher" })
            .count()) === 0,
      );
      assert.equal(await target.count(), 0);
      assert.equal(
        await account
          .getByLabel("User to add", { exact: true })
          .locator('option[value="new-researcher"]')
          .count(),
        0,
      );
      assert.equal(
        await account.getByLabel("Display name", { exact: true }).inputValue(),
        beforeProfile.name,
      );
      assert.deepEqual((await api("session/")).user, beforeProfile);
      const inactive = await context.request.post(base + "/api/login/", {
        data: {
          username: "new-researcher",
          password: "changed-user-password-753",
        },
        headers: { "X-CSRFToken": (await api("session/")).csrf },
      });
      assert.equal(inactive.status(), 401);
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "account-removal-mobile.png"),
        fullPage: true,
      });
    },
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "accounts-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "accounts-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "accounts-failure.png"),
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
