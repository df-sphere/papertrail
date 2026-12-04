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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-signin-"));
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
  async function paperHome() {
    await page.locator(".document").waitFor();
    await until(
      async () =>
        !(await page
          .getByRole("button", { name: "Tools · Agent staging", exact: true })
          .isDisabled()),
    );
    assert.equal(
      (await page.locator(".sidebar nav button.active").textContent()).trim(),
      "Paper",
    );
    assert.equal(
      await page.getByRole("dialog").count(),
      0,
      "No review should reopen after sign-in",
    );
    assert.equal(
      await page.getByRole("region", { name: "Personal Pending" }).count(),
      0,
    );
    assert.equal(
      await page.getByLabel("Workspace branch", { exact: true }).inputValue(),
      "master",
    );
    assert.equal(
      await page.getByLabel("Workspace revision", { exact: true }).inputValue(),
      "",
    );
  }
  const nav = (name) =>
    page
      .locator(".sidebar nav")
      .getByRole("button", { name: new RegExp("^" + name + "(?:\\s|$)") });
  const merge = () =>
    page.getByRole("dialog", { name: "Branch merge workspace", exact: true });
  async function openAndCloseMerge() {
    await page.locator("#paper-switch").selectOption(pid);
    await page
      .getByRole("button", { name: "Merge branches", exact: true })
      .click();
    await merge()
      .getByRole("heading", { name: "Merge branches", exact: true })
      .waitFor();
    await merge()
      .getByRole("button", { name: "Close merge workspace", exact: true })
      .click();
  }
  await page.goto(base);
  await login("alice");
  await paperHome();
  const pid = fixture.paper_ids[0],
    path = `papers/${pid}/`;
  const original = await api(path + "?branch=master");
  await api(path + "branches/", "POST", {
    name: "signin/source",
    from_branch: "master",
    base_commit: original.id,
    expected_head: original.id,
    note: "Synthetic sign-in fixture",
  });
  await api(path + "changes/", "POST", {
    branch: "signin/source",
    expected_head: (await api(path + "?branch=signin/source")).id,
    note: "Synthetic review fixture",
    command: {
      type: "metadata",
      title: "Sign-in regression paper",
      description: original.state.description,
    },
  });
  const heads = async () =>
    (await api(path + "branches/"))
      .filter((b) => !b.review)
      .map((b) => [b.name, b.head]);
  const before = await heads();
  await check(
    "signing back in from Pending opens the paper main page",
    async () => {
      await nav("Pending").click();
      await page.getByRole("region", { name: "Personal Pending" }).waitFor();
      await page
        .getByLabel("Action type", { exact: true })
        .selectOption("merge");
      await logout();
      await login("alice");
      await paperHome();
    },
  );
  await check(
    "a past merge request does not reopen on the same user's next sign-in",
    async () => {
      await openAndCloseMerge();
      await logout();
      await login("alice");
      await paperHome();
    },
  );
  await check(
    "switching accounts clears History and past merge requests",
    async () => {
      await openAndCloseMerge();
      await nav("History").click();
      await page
        .getByRole("heading", {
          name: "A traceable research record",
          exact: true,
        })
        .waitFor();
      await logout();
      await login("root");
      await paperHome();
    },
  );
  await check(
    "merge controls still work after sign-in and reset again on the next one",
    async () => {
      await openAndCloseMerge();
      await logout();
      await login("root");
      await paperHome();
    },
  );
  await check(
    "an explicitly opened saved review link still works through login",
    async () => {
      const target = await api(path + "?branch=master");
      const source = await api(path + "?branch=signin/source");
      const review = await api(path + "staging/", "POST", {
        title: "Saved sign-in review",
        branch: "master",
        expected_head: target.id,
        merge_source_branch: "signin/source",
        expected_source: source.id,
        review_first: true,
      });
      await logout();
      await page.goto(new URL(review.review_url, base).href);
      await login("root");
      await merge()
        .getByRole("heading", { name: review.title, exact: true })
        .waitFor();
      await merge()
        .getByRole("button", { name: "Close merge workspace", exact: true })
        .click();
      await logout();
      await login("root");
      await paperHome();
      assert.equal((await api(path + `staging/${review.id}/`)).id, review.id);
    },
  );
  assert.deepEqual(
    await heads(),
    before,
    "Sign-in/navigation must not change paper branches",
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "signin-browser-summary.json"),
    JSON.stringify(
      {
        passed: count,
        console_errors: errors,
        synthetic_only: true,
        paper_heads_unchanged: true,
      },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "signin-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "signin-failure.png"),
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
