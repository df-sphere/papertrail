import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import {
  readFileSync,
  writeFileSync,
  mkdtempSync,
  mkdirSync,
  rmSync,
  renameSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
import { chromium } from "playwright";

const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-repository-browser-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_PRODUCTION: "0",
  PAPER_DEMO_LOGIN: "1",
  PAPER_ALLOW_LOCAL_GIT_REMOTES: "1",
  PAPER_SYNC_INTERVAL: "5",
};
delete env.PGDATABASE;
let browser,
  server,
  sshServer,
  sshFixture,
  page,
  log = "",
  count = 0;
const errors = [];
async function check(label, fn) {
  await fn();
  count++;
  process.stdout.write(`PASS ${label}\n`);
}
async function until(fn) {
  for (let i = 0; i < 100; i++) {
    if (await fn()) return;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw Error("Condition did not become true");
}
const remote = resolve(runtime, "ssh-fixture/paper.git");
function git(...args) {
  return execFileSync("git", ["--git-dir", remote, ...args], {
    encoding: "utf8",
    stdio: ["pipe", "pipe", "pipe"],
  }).trim();
}
try {
  sshServer = spawn(
    python,
    ["ssh_test_server.py", resolve(runtime, "ssh-fixture")],
    {
      cwd: app,
      env,
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  sshFixture = await new Promise((done, fail) => {
    let data = "",
      error = "";
    const timer = setTimeout(
      () => fail(Error("SSH fixture did not start")),
      15000,
    );
    sshServer.stderr.on("data", (chunk) => (error += chunk));
    sshServer.once("exit", () => {
      clearTimeout(timer);
      fail(Error("SSH fixture exited: " + error));
    });
    sshServer.stdout.on("data", (chunk) => {
      data += chunk;
      if (data.includes("\n")) {
        clearTimeout(timer);
        done(JSON.parse(data.split("\n")[0]));
      }
    });
  });
  env.PAPER_SSH_KNOWN_HOSTS = sshFixture.known_hosts;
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
  server = spawn(python, ["serve.py", String(port)], {
    cwd: app,
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  server.stdout.on("data", (data) => (log += data));
  server.stderr.on("data", (data) => (log += data));
  await until(async () => {
    try {
      return (await fetch(base + "/api/session/")).ok;
    } catch {
      return false;
    }
  });
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1500, height: 1100 },
    permissions: ["clipboard-read", "clipboard-write"],
  });
  page = await context.newPage();
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(base);
  await page.getByLabel("Username", { exact: true }).fill("root");
  await page.getByLabel("Password", { exact: true }).fill(fixture.root);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page
    .getByRole("heading", {
      name: "Measuring urban canopy cooling",
      exact: true,
    })
    .waitFor();
  const csrf = (
    await (await context.request.get(base + "/api/session/")).json()
  ).csrf;
  async function api(path, method = "GET", data) {
    const response = await context.request.fetch(base + "/api/" + path, {
      method,
      data,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": crypto.randomUUID() },
    });
    const body = await response.json();
    assert.ok(response.ok(), JSON.stringify(body));
    return body;
  }
  let pid;
  const summary = () => page.locator(".branch-sync summary");
  await check(
    "root generates and copies a repository key; failed SSH authentication prevents cloning",
    async () => {
      await page
        .getByRole("button", { name: "Add paper", exact: true })
        .click();
      await page.getByLabel("SSH repository URL").fill(sshFixture.git_url);
      assert.equal(
        await page
          .getByRole("button", { name: "Clone and add paper" })
          .isEnabled(),
        false,
      );
      await page
        .getByRole("button", { name: "Generate repository key" })
        .click();
      await page.getByLabel("Repository public key").waitFor();
      const key = (await api("account/ssh-keys/"))[0];
      assert.equal(
        await page.getByLabel("Repository public key").inputValue(),
        key.public_key,
      );
      assert.equal(
        (
          await api("account/ssh-keys/", "POST", {
            git_url: sshFixture.git_url,
          })
        ).id,
        key.id,
      );
      assert.equal(JSON.stringify(key).includes("PRIVATE KEY"), false);
      await page
        .getByRole("button", { name: "Copy public key", exact: true })
        .click();
      await page.getByText("Public key copied.", { exact: true }).waitFor();
      assert.equal(
        await page.evaluate(() => navigator.clipboard.readText()),
        key.public_key,
      );
      await page
        .getByRole("button", { name: "Test connection", exact: true })
        .click();
      await page
        .getByRole("alert")
        .filter({ hasText: "SSH authentication failed" })
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Clone and add paper" })
          .isEnabled(),
        false,
      );
      assert.equal(git("for-each-ref"), "");
      writeFileSync(sshFixture.authorized_keys, key.public_key + "\n");
    },
  );
  await check(
    "authorized key verifies read access, URL changes reset the test, and setup fits mobile",
    async () => {
      await page
        .getByRole("button", { name: "Test connection", exact: true })
        .click();
      await page
        .getByText(
          "Read access verified. Write permission will be checked by the first push.",
          { exact: true },
        )
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Clone and add paper" })
          .isEnabled(),
        true,
      );
      await page
        .getByLabel("SSH repository URL")
        .fill(sshFixture.git_url + "-other");
      assert.equal(
        await page
          .getByRole("button", { name: "Clone and add paper" })
          .isEnabled(),
        false,
      );
      assert.equal(await page.getByLabel("Repository public key").count(), 0);
      await page.getByLabel("SSH repository URL").fill(sshFixture.git_url);
      await page
        .getByRole("button", { name: "Test connection", exact: true })
        .click();
      await page
        .getByText(
          "Read access verified. Write permission will be checked by the first push.",
          { exact: true },
        )
        .waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "repository-ssh-mobile.png"),
        fullPage: true,
      });
      await page.setViewportSize({ width: 1500, height: 1100 });
      await page.screenshot({
        path: resolve(output, "repository-ssh-setup.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "root clones an empty repository and the worker pushes the initial paper",
    async () => {
      await page
        .getByLabel("Title for an empty repository")
        .fill("Repository browser paper");
      await page.getByRole("button", { name: "Clone and add paper" }).click();
      await page
        .getByRole("heading", { name: "Repository browser paper", exact: true })
        .waitFor();
      pid = await page.getByLabel("Selected paper").inputValue();
      await until(() =>
        summary().getByText("Synchronized", { exact: true }).count(),
      );
      assert.ok(git("rev-parse", "refs/heads/master"));
      assert.equal(
        JSON.parse(git("show", "refs/heads/papertrail/archive:paper.json"))
          .paper_id,
        pid,
      );
    },
  );
  await check(
    "Papertrail logo returns from Experiments to the paper page",
    async () => {
      await page
        .getByRole("button", { name: "Experiments", exact: true })
        .click();
      await page.getByRole("heading", { name: "No experiments yet" }).waitFor();
      await page
        .getByRole("button", { name: "Papertrail · Paper home", exact: true })
        .click();
      await page
        .getByRole("heading", { name: "A place for your manuscript" })
        .waitFor();
      assert.match(await page.locator(".topbar").innerText(), /Paper/);
    },
  );
  await check(
    "paper details saved through the UI are automatically pushed",
    async () => {
      const before = git("rev-parse", "master");
      await page.getByRole("button", { name: "Edit details" }).click();
      await page
        .getByLabel("Title", { exact: true })
        .fill("Updated repository paper");
      await page.getByLabel("Change note").fill("Rename paper for review");
      await page.getByRole("button", { name: "Save to workspace" }).click();
      await page
        .getByRole("heading", { name: "Updated repository paper", exact: true })
        .waitFor();
      await until(() => git("rev-parse", "master") !== before);
      await until(() =>
        summary().getByText("Synchronized", { exact: true }).count(),
      );
    },
  );
  await check(
    "failed comment backup warns, retains database comments and retries successfully",
    async () => {
      renameSync(remote, remote + ".offline");
      const head = await api(`papers/${pid}/`);
      const saved = await api(`papers/${pid}/changes/`, "POST", {
        branch: "master",
        expected_head: head.id,
        note: "Review comment",
        command: {
          type: "comment",
          body: "Saved even when upstream is offline",
        },
      });
      await page
        .getByText(
          "Comments are saved in the database, but their Git backup failed.",
          { exact: true },
        )
        .waitFor();
      assert.equal((await api(`papers/${pid}/`)).id, head.id);
      await summary().click();
      await page.screenshot({
        path: resolve(output, "repository-sync-warning.png"),
        fullPage: true,
      });
      renameSync(remote + ".offline", remote);
      await until(() =>
        summary().getByText("Synchronized", { exact: true }).count(),
      );
      assert.equal(git("rev-parse", "master"), head.git_commit);
      assert.equal(await page.locator(".sync-warning").count(), 0);
    },
  );
  await check(
    "experiment and every branch synchronize, and periodic checks repair a missing ref",
    async () => {
      const head = await api(`papers/${pid}/`);
      const experiment = await api(`papers/${pid}/changes/`, "POST", {
        branch: "master",
        expected_head: head.id,
        note: "Add experiment",
        command: {
          type: "experiment",
          title: "A retained experiment",
          question: "Can it be recovered?",
        },
      });
      for (const name of ["draft/one", "draft/two"])
        await api(`papers/${pid}/branches/`, "POST", {
          name,
          from_branch: "master",
          base_commit: experiment.id,
          expected_head: experiment.id,
          note: "Independent branch",
        });
      await until(
        () =>
          git("for-each-ref", "--format=%(refname)", "refs/heads/draft").split(
            "\n",
          ).length === 2,
      );
      const expected = git("rev-parse", "refs/heads/draft/one");
      git("update-ref", "-d", "refs/heads/draft/one");
      await until(
        () =>
          git(
            "for-each-ref",
            "--format=%(objectname)",
            "refs/heads/draft/one",
          ) === expected,
      );
      await until(() =>
        page
          .locator(".sync-table tbody tr")
          .count()
          .then((n) => n === 3),
      );
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "repository-sync-mobile.png"),
        fullPage: true,
      });
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );
  await check(
    "root removes a paper without deleting its upstream and can restore it",
    async () => {
      const before = git("rev-parse", "master");
      await page.getByRole("button", { name: /Account & agents/ }).click();
      const row = page
        .locator(".repository-row")
        .filter({ hasText: "Updated repository paper" });
      await row
        .getByRole("button", { name: "Remove paper", exact: true })
        .click();
      await row.getByRole("button", { name: "Confirm removal" }).click();
      await page
        .getByRole("heading", {
          name: "Measuring urban canopy cooling",
          exact: true,
        })
        .waitFor();
      assert.equal(git("rev-parse", "master"), before);
      assert.equal(
        (await api("papers/")).some((paper) => paper.id === pid),
        false,
      );
      await page
        .getByRole("button", { name: "Add paper", exact: true })
        .click();
      await page.getByLabel("SSH repository URL").fill(sshFixture.git_url);
      await page.getByLabel("Repository public key").waitFor();
      await page
        .getByRole("button", { name: "Test connection", exact: true })
        .click();
      await page
        .getByText(
          "Read access verified. Write permission will be checked by the first push.",
          { exact: true },
        )
        .waitFor();
      await page
        .getByLabel("Title for an empty repository")
        .fill("Do not replace saved title");
      await page.getByRole("button", { name: "Clone and add paper" }).click();
      await page
        .getByRole("heading", { name: "Updated repository paper", exact: true })
        .waitFor();
      assert.equal(await page.getByLabel("Selected paper").inputValue(), pid);
      const state = (await api(`papers/${pid}/`)).state;
      assert.equal(
        Object.values(state.experiments)[0].title,
        "A retained experiment",
      );
      assert.equal(
        Object.values((await api(`papers/${pid}/discussions/`)).threads)[0].comments[0].body,
        "Saved even when upstream is offline",
      );
    },
  );
  await check(
    "invalid repository shows a useful error and does not register a paper",
    async () => {
      const invalid = resolve(runtime, "invalid.git");
      execFileSync("git", ["clone", "--bare", remote, invalid], {
        stdio: "pipe",
      });
      execFileSync("git", [
        "--git-dir",
        invalid,
        "update-ref",
        "-d",
        "refs/heads/papertrail/archive",
      ]);
      const before = (await api("papers/")).length;
      await page
        .getByRole("button", { name: "Add paper", exact: true })
        .click();
      await page.getByLabel("SSH repository URL").fill(invalid);
      await page.getByLabel("Use existing server SSH configuration").check();
      await page
        .getByRole("button", { name: "Test connection", exact: true })
        .click();
      await page
        .getByText(
          "Read access verified. Write permission will be checked by the first push.",
          { exact: true },
        )
        .waitFor();
      await page.getByRole("button", { name: "Clone and add paper" }).click();
      await page
        .getByRole("alert")
        .filter({ hasText: "not a valid Papertrail repository" })
        .waitFor();
      assert.equal((await api("papers/")).length, before);
      await page.getByRole("button", { name: "Close", exact: true }).click();
    },
  );
  await check(
    "root can recover the public key and retest access from Account settings",
    async () => {
      await page.getByRole("button", { name: /Account & agents/ }).click();
      const menu = page.getByRole("dialog", {
        name: "Account & agents",
        exact: true,
      });
      const keys = menu.locator(".repository-keys");
      await keys
        .locator("summary")
        .filter({ hasText: sshFixture.git_url })
        .click();
      const key = (await api("account/ssh-keys/"))[0];
      assert.equal(
        await keys.getByLabel("Repository public key").inputValue(),
        key.public_key,
      );
      const tested = page.waitForResponse(
        (response) =>
          response.url().endsWith("/api/account/repository-connection/") &&
          response.request().method() === "POST",
      );
      await keys
        .getByRole("button", { name: "Test connection", exact: true })
        .click();
      assert.equal((await (await tested).json()).ok, true);
      await keys
        .locator(".connection-result.success")
        .filter({
          hasText:
            "Read access verified. Write permission will be checked by the first push.",
        })
        .waitFor();
      await menu.getByLabel("Theme", { exact: true }).selectOption("dark");
      await until(() =>
        page
          .locator("html")
          .getAttribute("data-theme")
          .then((value) => value === "dark"),
      );
      await keys.screenshot({
        path: resolve(output, "repository-ssh-account-dark.png"),
      });
      await page.getByRole("button", { name: "Close", exact: true }).click();
    },
  );
  await check(
    "periodic synchronization continues with the browser closed",
    async () => {
      const expected = git("rev-parse", "refs/heads/draft/two");
      await context.close();
      git("update-ref", "-d", "refs/heads/draft/two");
      await until(
        () =>
          git(
            "for-each-ref",
            "--format=%(objectname)",
            "refs/heads/draft/two",
          ) === expected,
      );
    },
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "repositories-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "repositories-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "repositories-failure.png"),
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
  if (sshServer && sshServer.exitCode === null) {
    const exited = new Promise((r) => sshServer.once("exit", r));
    sshServer.kill("SIGTERM");
    await exited;
  }
  rmSync(runtime, { recursive: true, force: true });
}
