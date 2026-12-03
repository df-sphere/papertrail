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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-room-remove-"));
const out = resolve(app, "test-results");
mkdirSync(out, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_FRONTEND_ROOT: resolve(app, ".runtime/room-remove-dist"),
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
  async function api(context, path, method = "GET", body, status = 200) {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const r = await context.request.fetch(base + "/api/" + path, {
      method,
      data: body,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": crypto.randomUUID() },
    });
    const value = await r.json();
    assert.equal(r.status(), status, JSON.stringify(value));
    return value;
  }
  async function user(username) {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 1050 },
    });
    await api(context, "login/", "POST", {
      username,
      password: fixture[username],
    });
    const ui = await context.newPage();
    ui.on("pageerror", (e) => errors.push(e.message));
    await ui.goto(base);
    await ui.locator("#paper-switch").selectOption(fixture.paper_ids[0]);
    return { context, ui };
  }
  const alice = await user("alice"),
    root = await user("root"),
    prof = await user("professor");
  page = alice.ui;
  const pid = fixture.paper_ids[0],
    rooms = `papers/${pid}/rooms/`;
  const before = (await api(alice.context, `papers/${pid}/branches/`)).map(
    (b) => [b.name, b.head],
  );
  const participants = await api(alice.context, `papers/${pid}/participants/`);
  const professor = participants.find(
    (p) => p.username === "professor" && p.kind === "user",
  );
  assert.ok(professor);
  const nav = (ui, name) =>
    ui
      .locator(".sidebar nav")
      .getByRole("button", { name: new RegExp("^" + name + "(?:\\s|$)") });
  const selectRoom = async (ui, name) => {
    await nav(ui, "Chat").click();
    await ui.locator(".chat-room-entry").filter({ hasText: name }).click();
    await ui
      .locator(".chat-room-heading")
      .getByRole("heading", { name, exact: true })
      .waitFor();
  };

  const rootUser = participants.find(
    (p) => p.username === "root" && p.kind === "user",
  );
  const agent = await api(
    alice.context,
    "agents/",
    "POST",
    { name: "room_bot", paper_ids: [pid] },
    201,
  );
  const profAgent = await api(
    prof.context,
    "agents/",
    "POST",
    { name: "review_bot", paper_ids: [pid] },
    201,
  );
  const room = await api(
    alice.context,
    rooms,
    "POST",
    {
      title: "Removal workflow",
      description: "Synthetic membership checks",
      member_ids: [
        professor.id.replace("human:", ""),
        rootUser.id.replace("human:", ""),
      ],
    },
    201,
  );
  const prefix = rooms + room.id + "/";
  await api(alice.context, prefix + "members/", "POST", { agent_id: agent.id });
  await api(prof.context, prefix + "members/", "POST", {
    agent_id: profAgent.id,
  });
  await api(
    prof.context,
    prefix + "messages/",
    "POST",
    { body: "Keep this contribution after removal." },
    201,
  );
  const writes = [];
  for (const ui of [page, prof.ui, root.ui])
    ui.on("request", (r) => {
      if (r.method() === "POST" && r.url().includes("/members/remove/"))
        writes.push(r.postDataJSON());
    });
  const panel = (ui) =>
    ui.getByRole("region", { name: "Room members", exact: true });
  const dialog = (ui) => ui.locator(".room-remove-dialog");
  async function openMembers(ui, title = room.title) {
    await selectRoom(ui, title);
    await ui.getByRole("button", { name: /^Members \(/ }).click();
    await panel(ui)
      .getByRole("button", { name: "Remove member", exact: true })
      .waitFor();
  }
  async function openPicker(ui) {
    await panel(ui)
      .getByRole("button", { name: "Remove member", exact: true })
      .click();
    await ui
      .getByRole("dialog", { name: "Remove a room member", exact: true })
      .waitFor();
    assert.equal(
      await dialog(ui).locator("input[type=radio]:checked").count(),
      0,
    );
    assert.equal(
      await dialog(ui)
        .getByRole("button", { name: "Continue", exact: true })
        .isEnabled(),
      false,
    );
  }
  async function selectTarget(ui, name) {
    await dialog(ui)
      .getByRole("radio", { name: new RegExp("^" + name + "\\b") })
      .check();
    await dialog(ui)
      .getByRole("button", { name: "Continue", exact: true })
      .click();
  }
  async function cancel(ui) {
    await dialog(ui)
      .getByRole("button", { name: "Cancel", exact: true })
      .click();
    await dialog(ui).waitFor({ state: "hidden" });
  }
  await check(
    "one removal control, no preselected member and cancel/escape leave membership unchanged",
    async () => {
      await openMembers(page);
      await panel(page)
        .locator("li")
        .getByText("review_bot (professor)", { exact: true })
        .waitFor();
      assert.equal(
        await panel(page)
          .getByRole("button", { name: "Remove member", exact: true })
          .count(),
        1,
      );
      assert.equal(await panel(page).locator("li button").count(), 0);
      await openPicker(page);
      await cancel(page);
      await openPicker(page);
      await page.keyboard.press("Escape");
      await dialog(page).waitFor({ state: "hidden" });
      assert.equal(
        await panel(page)
          .getByRole("button", { name: "Remove member", exact: true })
          .evaluate((el) => el === document.activeElement),
        true,
      );
      assert.equal(writes.length, 0);
      assert.equal(
        (await api(alice.context, prefix + "members/")).items.length,
        3,
      );
    },
  );
  await check(
    "search, explicit selection and separate named confirmation do not submit removal",
    async () => {
      await openPicker(page);
      await dialog(page)
        .getByRole("searchbox", { name: "Search members" })
        .fill("PROFESSOR");
      assert.equal(await dialog(page).getByRole("radio").count(), 2);
      await selectTarget(page, "professor");
      await page
        .getByRole("dialog", { name: "Confirm member removal" })
        .waitFor();
      await dialog(page).getByText("professor", { exact: true }).waitFor();
      assert.match(
        await dialog(page).textContent(),
        /their agents will lose access/,
      );
      assert.equal(
        await dialog(page)
          .getByRole("button", { name: "Cancel", exact: true })
          .evaluate((el) => el === document.activeElement),
        true,
      );
      await dialog(page)
        .getByRole("button", { name: "Back", exact: true })
        .click();
      await dialog(page)
        .getByRole("searchbox", { name: "Search members" })
        .fill("room_bot");
      assert.equal(await dialog(page).locator("input:checked").count(), 0);
      assert.equal(
        await dialog(page)
          .getByRole("button", { name: "Continue", exact: true })
          .isEnabled(),
        false,
      );
      await cancel(page);
      assert.equal(writes.length, 0);
    },
  );
  await check(
    "ordinary members can select only themselves and their own agents",
    async () => {
      await openMembers(prof.ui);
      await panel(prof.ui)
        .locator("li")
        .getByText("review_bot (professor)", { exact: true })
        .waitFor();
      await openPicker(prof.ui);
      assert.equal(await dialog(prof.ui).getByRole("radio").count(), 2);
      assert.equal(
        await dialog(prof.ui)
          .getByRole("radio", { name: /^alice/ })
          .count(),
        0,
      );
      assert.equal(
        await dialog(prof.ui)
          .getByRole("radio", { name: /^room_bot/ })
          .count(),
        0,
      );
      await cancel(prof.ui);
      assert.equal(writes.length, 0);
    },
  );
  await check(
    "server rejection is visible beside confirmation and retains the selected member",
    async () => {
      const handler = (route) =>
        route.fulfill({
          status: 403,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Synthetic permission change" }),
        });
      await page.route("**/api/" + prefix + "members/remove/", handler);
      try {
        await openPicker(page);
        await selectTarget(page, "professor");
        await dialog(page)
          .getByRole("button", { name: "Confirm removal", exact: true })
          .click();
        await dialog(page)
          .getByRole("alert")
          .getByText("Synthetic permission change", { exact: true })
          .waitFor();
        await dialog(page).getByText("professor", { exact: true }).waitFor();
        assert.equal(
          (await api(alice.context, prefix + "members/")).items.length,
          3,
        );
        await cancel(page);
      } finally {
        await page.unroute("**/api/" + prefix + "members/remove/", handler);
      }
    },
  );
  await check(
    "explicit agent confirmation submits once and retains human members",
    async () => {
      const count = writes.length;
      await openPicker(page);
      await selectTarget(page, "room_bot");
      await dialog(page)
        .getByRole("button", { name: "Confirm removal", exact: true })
        .evaluate((el) => {
          el.click();
          el.click();
        });
      await dialog(page).waitFor({ state: "hidden" });
      const roster = await api(alice.context, prefix + "members/");
      assert.equal(
        roster.agents.some((a) => a.id === agent.id),
        false,
      );
      assert.equal(roster.items.length, 3);
      assert.equal(writes.length, count + 1);
      assert.deepEqual(writes.at(-1), { agent_id: agent.id, confirmed: true });
    },
  );
  await check(
    "person confirmation removes room access and owned agents while preserving history and paper access",
    async () => {
      await openPicker(page);
      await selectTarget(page, "professor");
      await dialog(page)
        .getByRole("button", { name: "Confirm removal", exact: true })
        .click();
      await dialog(page).waitFor({ state: "hidden" });
      const roster = await api(alice.context, prefix + "members/");
      assert.equal(
        roster.items.some((p) => p.username === "professor"),
        false,
      );
      assert.equal(roster.agents.length, 0);
      assert.equal(
        (await api(alice.context, prefix + "messages/")).items[0].body,
        "Keep this contribution after removal.",
      );
      assert.equal((await api(prof.context, prefix)).is_member, false);
      await api(prof.context, prefix + "messages/", "GET", undefined, 404);
      assert.ok(
        (await api(prof.context, `papers/${pid}/participants/`)).some(
          (p) => p.username === "professor",
        ),
      );
    },
  );
  await check(
    "membership changes invalidate an open confirmation instead of selecting another person",
    async () => {
      await openPicker(page);
      await selectTarget(page, "root");
      const count = writes.length;
      await api(alice.context, prefix + "members/remove/", "POST", {
        user_id: rootUser.id.replace("human:", ""),
        confirmed: true,
      });
      await page
        .getByRole("dialog", { name: "Remove a room member", exact: true })
        .waitFor();
      await dialog(page)
        .getByRole("alert")
        .getByText("Room membership changed. Choose a member again.", {
          exact: true,
        })
        .waitFor();
      assert.equal(await dialog(page).locator("input:checked").count(), 0);
      assert.equal(
        await dialog(page)
          .getByRole("button", { name: "Continue", exact: true })
          .isEnabled(),
        false,
      );
      assert.equal(writes.length, count);
      await cancel(page);
    },
  );
  await check(
    "last person is protected and the picker fits dark and narrow layouts",
    async () => {
      await page.evaluate(
        () => (document.documentElement.dataset.theme = "dark"),
      );
      await page.setViewportSize({ width: 600, height: 850 });
      await openPicker(page);
      const last = dialog(page).getByRole("radio", { name: /^alice/ });
      assert.equal(await last.isEnabled(), false);
      await dialog(page)
        .getByText("Add another person before the last person leaves.", {
          exact: true,
        })
        .waitFor();
      const box = await dialog(page).boundingBox();
      assert.ok(box.x >= 0 && box.x + box.width <= 600);
      await page.screenshot({
        path: resolve(out, "room-remove-dark.png"),
        fullPage: true,
      });
      await cancel(page);
    },
  );
  await check(
    "leaving uses the same deliberate flow and removes only that room membership",
    async () => {
      const leaving = await api(
        prof.context,
        rooms,
        "POST",
        {
          title: "Leave workflow",
          description: "Synthetic self-removal",
          member_ids: [
            participants
              .find((p) => p.kind === "user" && p.username === "alice")
              .id.replace("human:", ""),
          ],
        },
        201,
      );
      await openMembers(prof.ui, leaving.title);
      await openPicker(prof.ui);
      await selectTarget(prof.ui, "professor");
      await prof.ui
        .getByRole("dialog", { name: "Leave room?", exact: true })
        .waitFor();
      await dialog(prof.ui)
        .getByRole("button", { name: "Confirm leave room", exact: true })
        .click();
      await dialog(prof.ui).waitFor({ state: "hidden" });
      await prof.ui
        .getByText("Join this room to read its messages and attachments.", {
          exact: true,
        })
        .waitFor();
      assert.equal(
        (await api(prof.context, rooms + leaving.id + "/")).is_member,
        false,
      );
    },
  );
  assert.deepEqual(
    (await api(alice.context, `papers/${pid}/branches/`)).map((b) => [
      b.name,
      b.head,
    ]),
    before,
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(out, "room-remove-browser.json"),
    JSON.stringify(
      { passed: count, errors, contentHeadsUnchanged: true, modelCalls: false },
      null,
      2,
    ),
  );
  console.log(`${count} browser workflows passed`);
} catch (error) {
  if (page)
    await page
      .screenshot({
        path: resolve(out, "room-remove-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
  throw error;
} finally {
  await browser?.close();
  if (server) {
    server.kill("SIGTERM");
    await new Promise((r) => {
      server.once("exit", r);
      setTimeout(r, 3000);
    });
  }
  writeFileSync(resolve(out, "room-remove-server.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
