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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-email-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_FRONTEND_ROOT:
    process.env.PAPER_FRONTEND_ROOT || resolve(app, "frontend/dist"),
  PAPER_PRODUCTION: "0",
  PAPER_DEMO_LOGIN: "1",
  RESEND_API_KEY: "synthetic-never-sent",
  PAPER_EMAIL_FROM: "notify@example.org",
  PAPER_PUBLIC_URL: "https://papers.example.org",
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
  });
  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  async function api(path, method = "GET", body) {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await context.request.fetch(base + "/api/" + path, {
      method,
      data: body,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": crypto.randomUUID() },
    });
    const value = await response.json();
    assert.ok(response.ok(), JSON.stringify(value));
    return value;
  }
  async function login(username) {
    await page.getByLabel("Username", { exact: true }).fill(username);
    await page.getByLabel("Password", { exact: true }).fill(fixture[username]);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page
      .getByRole("button", {
        name: "Account & agents · Preferences",
        exact: true,
      })
      .waitFor();
    assert.equal(
      (await page.locator(".account strong").textContent()).trim(),
      username,
    );
  }
  async function logout() {
    await page
      .getByRole("button", {
        name: "Account & agents · Preferences",
        exact: true,
      })
      .click();
    await page
      .getByRole("dialog", { name: "Account & agents", exact: true })
      .getByRole("button", { name: "Sign out", exact: true })
      .click();
    await page.getByRole("button", { name: "Sign in", exact: true }).waitFor();
  }
  const account = page.getByRole("dialog", {
    name: "Account & agents",
    exact: true,
  });
  const email = account.getByRole("region", {
    name: "Email notifications",
    exact: true,
  });
  async function openAccount() {
    await page
      .getByRole("button", {
        name: "Account & agents · Preferences",
        exact: true,
      })
      .click();
    await account.getByRole("tab", { name: "Email", exact: true }).click();
    await email.getByLabel("Email address", { exact: true }).waitFor();
  }
  async function closeAccount() {
    await account.getByRole("button", { name: "Close", exact: true }).click();
  }
  function deliveries() {
    const code =
      "import os,json; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); import django; django.setup(); from workspace.models import EmailDelivery; print(json.dumps(list(EmailDelivery.objects.values('category','status','payload','reference'))))";
    return JSON.parse(
      execFileSync(python, ["-c", code], {
        cwd: app,
        env,
        encoding: "utf8",
      }),
    );
  }
  await page.goto(base);
  await login("alice");
  const pid = fixture.paper_ids[0];
  const heads = (await api(`papers/${pid}/branches/`)).map((row) => [
    row.name,
    row.head,
  ]);
  await check(
    "account tabs show one section, preserve input and support keyboard navigation",
    async () => {
      await openAccount();
      assert.deepEqual(await account.getByRole("tab").allTextContents(), [
        "Appearance",
        "Email",
        "Agents",
        "Profile",
      ]);
      assert.equal(await account.getByRole("tabpanel").count(), 1);
      await email
        .getByLabel("Email address", { exact: true })
        .fill("unfinished@example.org");
      await account
        .getByRole("tab", { name: "Email", exact: true })
        .press("ArrowRight");
      assert.equal(
        await account
          .getByRole("tab", { name: "Agents", exact: true })
          .getAttribute("aria-selected"),
        "true",
      );
      await account
        .getByRole("heading", { name: "Your agents", exact: true })
        .waitFor();
      await page.keyboard.press("End");
      await account.getByLabel("Current password", { exact: true }).waitFor();
      await page.keyboard.press("Home");
      await account.getByLabel("Theme", { exact: true }).waitFor();
      await page.keyboard.press("ArrowLeft");
      assert.equal(
        await account
          .getByRole("tab", { name: "Profile", exact: true })
          .getAttribute("aria-selected"),
        "true",
      );
      await account.getByRole("tab", { name: "Email", exact: true }).click();
      assert.equal(
        await email.getByLabel("Email address", { exact: true }).inputValue(),
        "unfinished@example.org",
      );
      assert.equal(await account.getByRole("tabpanel").count(), 1);
      await closeAccount();
    },
  );
  await check(
    "email saves without a password and still requires verification",
    async () => {
      await openAccount();
      assert.equal(await email.locator('input[type="password"]').count(), 0);
      await email
        .getByLabel("Email address", { exact: true })
        .fill("alice-mail@example.org");
      await email
        .getByRole("button", { name: "Save email address", exact: true })
        .click();
      await email.getByText("Not verified", { exact: true }).waitFor();
      assert.equal(
        (await api("account/email/")).address,
        "alice-mail@example.org",
      );
    },
  );
  await check(
    "verification handles wrong codes then confirms only this account",
    async () => {
      const row = deliveries().find((item) => item.category === "verify");
      const code = row.payload.text.match(/code is (\d{6})/)[1];
      await email
        .getByLabel("Verification code", { exact: true })
        .fill(code === "000000" ? "111111" : "000000");
      await email
        .getByRole("button", { name: "Verify email", exact: true })
        .click();
      await email
        .getByRole("alert")
        .filter({ hasText: "Incorrect verification code" })
        .waitFor();
      await email.getByLabel("Verification code", { exact: true }).fill(code);
      await email
        .getByRole("button", { name: "Verify email", exact: true })
        .click();
      await email.getByText("Verified", { exact: true }).waitFor();
      assert.equal((await api("account/email/")).verified, true);
    },
  );
  await check(
    "notification category switches persist in the database across login",
    async () => {
      await email
        .getByRole("checkbox", {
          name: "Enable email notifications",
          exact: true,
        })
        .check();
      await until(
        async () => (await api("account/preferences/")).emailNotifications,
      );
      await email
        .getByRole("checkbox", {
          name: "General paper and experiment comments",
          exact: true,
        })
        .check();
      await until(
        async () => (await api("account/preferences/")).emailGeneralComments,
      );
      await closeAccount();
      await logout();
      await login("alice");
      await openAccount();
      assert.equal(
        await email
          .getByRole("checkbox", {
            name: "Enable email notifications",
            exact: true,
          })
          .isChecked(),
        true,
      );
      assert.equal(
        await email
          .getByRole("checkbox", {
            name: "General paper and experiment comments",
            exact: true,
          })
          .isChecked(),
        true,
      );
      await closeAccount();
    },
  );
  let thread;
  await check(
    "a collaborator comment creates a durable notification without sending during requests",
    async () => {
      await logout();
      await login("root");
      await openAccount();
      assert.deepEqual(await account.getByRole("tab").allTextContents(), ["Appearance", "Email", "Agents", "People", "Papers", "Profile"]);
      await account.getByRole("tab", {name:"People",exact:true}).click();
      await account.getByRole("heading", {name:"Add a collaborator",exact:true}).waitFor();
      assert.equal(await account.getByRole("tabpanel").count(), 1);
      await account.getByRole("tab", {name:"Papers",exact:true}).click();
      await account.getByRole("button", {name:"Add paper",exact:true}).waitFor();
      await account.getByRole("tab", {name:"Appearance",exact:true}).click();
      await page.screenshot({path: resolve(output,"settings-tabs-root-light.png")});
      await closeAccount();
      const people = await api(`papers/${pid}/participants/`);
      const alice = people.find(
        (person) => person.username === "alice" && person.kind === "user",
      );
      const head = await api(`papers/${pid}/?branch=master`);
      const result = await api(`papers/${pid}/discussions/`, "POST", {
        branch: "master",
        commit_id: head.id,
        command: {
          type: "comment",
          body: "Please review this notification example",
          recipient: { kind: "user", id: alice.id },
        },
      });
      thread = result.event.thread.id;
      const row = deliveries().find((item) => item.category === "comment");
      assert.ok(row);
      assert.equal(row.status, "pending");
      assert.equal(row.reference.thread_id, thread);
      assert.equal((await api("account/email/")).address, "");
    },
  );
  await check(
    "email link survives login and highlights the correct Pending item",
    async () => {
      await logout();
      await page.goto(`${base}/?pending=${pid}&focus=${thread}`);
      await login("alice");
      const focused = page.locator(".email-notification-focus");
      await focused.waitFor();
      assert.match(
        await focused.textContent(),
        /Please review this notification example/,
      );
      assert.equal(
        await focused.evaluate((el) => document.activeElement === el),
        true,
      );
      assert.match(
        await page.locator(".sidebar nav button.active").textContent(),
        /^Pending/,
      );
      await page
        .getByRole("button", { name: "Papertrail · Paper home", exact: true })
        .click();
      await page.locator(".document").waitFor();
      assert.equal(new URL(page.url()).searchParams.has("pending"), false);
    },
  );
  await check(
    "email settings remain readable in dark mode on a narrow screen",
    async () => {
      await openAccount();
      await account
        .getByRole("tab", { name: "Appearance", exact: true })
        .click();
      await account.getByLabel("Theme", { exact: true }).selectOption("dark");
      await account.getByRole("tab", { name: "Email", exact: true }).click();
      await until(async () => (await api("account/preferences/")).darkMode);
      await page.setViewportSize({ width: 390, height: 844 });
      await email.scrollIntoViewIfNeeded();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "email-settings-mobile.png"),
      });
      await page.setViewportSize({ width: 1440, height: 1050 });
    },
  );
  await check(
    "removing an address preserves preferences while disabling future delivery",
    async () => {
      await email
        .getByRole("button", { name: "Remove email address", exact: true })
        .click();
      await email
        .getByRole("status")
        .filter({ hasText: "Email address removed" })
        .waitFor();
      const state = await api("account/email/");
      assert.equal(state.address, "");
      assert.equal(state.verified, false);
      assert.equal(
        (await api("account/preferences/")).emailNotifications,
        true,
      );
      await closeAccount();
    },
  );
  await check(
    "unconfigured sender status explains setup without exposing credentials",
    async () => {
      await page.route("**/api/account/email/", async (route) => {
        const response = await route.fetch();
        const body = await response.json();
        await route.fulfill({ response, json: { ...body, configured: false } });
      });
      await openAccount();
      await email.getByText(/Email sending is not configured yet/).waitFor();
      assert.equal(
        await email.getByLabel("Verification code", { exact: true }).count(),
        0,
      );
      assert.ok(!(await email.textContent()).includes("synthetic-never-sent"));
    },
  );
  assert.deepEqual(
    (await api(`papers/${pid}/branches/`)).map((row) => [row.name, row.head]),
    heads,
  );
  assert.ok(deliveries().every((row) => row.status !== "sent"));
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "email-browser-summary.json"),
    JSON.stringify(
      {
        passed: count,
        console_errors: errors,
        synthetic_only: true,
        emails_sent: 0,
        paper_heads_unchanged: true,
      },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "email-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "email-failure.png"),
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
