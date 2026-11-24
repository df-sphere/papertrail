// Focused entry point for the chart scenarios; the full browser suite also runs them.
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
import { evidenceBrowserChecks } from "./evidence-browser.mjs";
import { collapseBrowserChecks } from "./collapse-browser.mjs";
import { commentBrowserChecks } from "./comment-browser.mjs";
import { preferenceBrowserChecks } from "./preference-browser.mjs";
import { ownershipBrowserChecks } from "./ownership-browser.mjs";
import { themeBrowserChecks } from "./theme-browser.mjs";
const themeOnly = process.argv.includes("--theme-only");
const ownershipOnly = process.argv.includes("--ownership-only");
const collapseOnly = process.argv.includes("--collapse-only");
const commentsOnly = process.argv.includes("--comments-only");
const preferencesOnly = process.argv.includes("--preferences-only");
const report = themeOnly
  ? "theme-browser-summary.json"
  : ownershipOnly
    ? "ownership-browser-summary.json"
    : preferencesOnly
      ? "preferences-browser-summary.json"
      : commentsOnly
        ? "comments-browser-summary.json"
        : collapseOnly
          ? "collapse-browser-summary.json"
          : "evidence-browser-summary.json";

const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-chart-browser-"));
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
try {
  for (const args of [
    ["migrate", "--noinput"],
    ["seed_demo"],
    ...(collapseOnly ||
    commentsOnly ||
    preferencesOnly ||
    ownershipOnly ||
    themeOnly
      ? [["seed_chart_demo"], ["seed_table_demo"]]
      : []),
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
  await new Promise((resolve) => probe.listen(0, "127.0.0.1", resolve));
  const port = probe.address().port;
  await new Promise((resolve) => probe.close(resolve));
  const base = `http://127.0.0.1:${port}`;
  server = spawn(
    python,
    ["manage.py", "runserver", `127.0.0.1:${port}`, "--noreload"],
    { cwd: app, env, stdio: ["ignore", "pipe", "pipe"] },
  );
  server.stdout.on("data", (data) => {
    log += data;
  });
  server.stderr.on("data", (data) => {
    log += data;
  });
  for (let attempt = 0; ; attempt++) {
    try {
      if ((await fetch(base + "/api/session/")).ok) break;
    } catch {}
    if (attempt > 100) throw Error("Chart browser server did not start");
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  browser = await chromium.launch({ headless: true });
  async function session(username) {
    const context = await browser.newContext({
      viewport: { width: 1500, height: 1100 },
    });
    let csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const login = await context.request.post(base + "/api/login/", {
      headers: { "X-CSRFToken": csrf },
      data: { username, password: fixture[username] },
    });
    assert.equal(login.status(), 200);
    csrf = (await (await context.request.get(base + "/api/session/")).json())
      .csrf;
    return {
      context,
      api: async (path, method = "GET", data) => {
        const response = await context.request.fetch(base + "/api/" + path, {
          method,
          data,
          headers: {
            "X-CSRFToken": csrf,
            "Idempotency-Key": crypto.randomUUID(),
          },
        });
        const result = await response.json();
        assert.ok(response.ok(), JSON.stringify(result));
        return result;
      },
    };
  }
  const alice = await session("alice"),
    root = await session("root");
  page = await alice.context.newPage();
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(base);
  await page.getByLabel("Selected paper").waitFor();
  async function check(label, callback) {
    await callback();
    count++;
    process.stdout.write("PASS " + label + "\n");
  }
  await (
    themeOnly
      ? themeBrowserChecks
      : ownershipOnly
        ? ownershipBrowserChecks
        : preferencesOnly
          ? preferenceBrowserChecks
          : commentsOnly
            ? commentBrowserChecks
            : collapseOnly
              ? collapseBrowserChecks
              : evidenceBrowserChecks
  )({
    page,
    api: alice.api,
    rootApi: root.api,
    pid: fixture.paper_ids[0],
    output,
    check,
    app,
    runtime,
    python,
    fixture,
  });
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, report),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
  process.stdout.write(`${count} chart browser scenarios passed.\n`);
} catch (error) {
  writeFileSync(
    resolve(output, report),
    JSON.stringify(
      {
        passed: count,
        failed: true,
        error: String(error),
        console_errors: errors,
      },
      null,
      2,
    ),
  );
  writeFileSync(resolve(output, "evidence-server.log"), log);
  await page
    ?.screenshot({
      path: resolve(output, "evidence-failure.png"),
      fullPage: true,
    })
    .catch(() => {});
  throw error;
} finally {
  await browser?.close();
  if (server && server.exitCode === null) {
    server.kill("SIGTERM");
    await new Promise((resolve) => server.once("exit", resolve));
  }
  rmSync(runtime, { recursive: true, force: true });
}
