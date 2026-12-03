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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-room-chat-"));
const out = resolve(app, "test-results");
mkdirSync(out, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_FRONTEND_ROOT: resolve(app, ".runtime/inbox-dist"),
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
  let room, message, reply;
  await check(
    "required room description, explicit membership and directory visibility",
    async () => {
      await nav(page, "Chat").click();
      await page.getByRole("button", { name: "New room", exact: true }).click();
      await page
        .locator(".room-create")
        .getByLabel("Room name")
        .fill("Methods lab");
      await page
        .getByLabel("What is this room about?")
        .fill("Discuss reproducibility and fitting methods.");
      await page
        .getByLabel("Initial room members")
        .selectOption(professor.id.replace("human:", ""));
      await page
        .getByRole("button", { name: "Create room", exact: true })
        .click();
      await page
        .locator(".chat-room-heading")
        .getByRole("heading", { name: "Methods lab" })
        .waitFor();
      room = (await api(alice.context, rooms)).items.find(
        (r) => r.title === "Methods lab",
      );
      assert.ok(room);
      assert.equal(room.member_count, 2);
      await selectRoom(root.ui, "Methods lab");
      await root.ui
        .getByText("Join this room to read its messages and attachments.")
        .waitFor();
      assert.equal(await root.ui.locator("#room-message-input").count(), 0);
      await api(
        root.context,
        rooms + room.id + "/messages/",
        "GET",
        undefined,
        404,
      );
    },
  );
  await check("member roster and editable room description", async () => {
    await page.getByRole("button", { name: /^Members \(/ }).click();
    const panel = page.getByRole("region", { name: "Room members" });
    await panel.getByText("professor", { exact: true }).waitFor();
    await panel.getByText("Edit room details", { exact: true }).click();
    await panel
      .getByLabel("Description", { exact: true })
      .fill("Reproducibility, tables and fit comparisons.");
    await panel.getByRole("button", { name: "Save room details" }).click();
    await until(
      async () =>
        (await api(root.context, rooms + room.id + "/")).description ===
        "Reproducibility, tables and fit comparisons.",
    );
    await page.getByRole("button", { name: /^Members \(/ }).click();
  });
  await check(
    "chat messages stay chronological, replies quote originals and ordinary messages are not pending",
    async () => {
      await page.locator("#room-message-input").fill("First ordinary message");
      await page.getByRole("button", { name: "Send", exact: true }).click();
      await page
        .locator(".room-message-body")
        .getByText("First ordinary message", { exact: true })
        .waitFor();
      message = (await api(alice.context, rooms + room.id + "/messages/"))
        .items[0];
      assert.equal(
        (await api(alice.context, `papers/${pid}/pending/?kind=tagged_comment`))
          .total,
        0,
      );
      await selectRoom(prof.ui, "Methods lab");
      const original = prof.ui.locator("#chat-message-" + message.id);
      await original
        .getByRole("button", { name: "Reply", exact: true })
        .click();
      await prof.ui
        .locator("#room-message-input")
        .fill("Reply appended at the bottom");
      await prof.ui.getByRole("button", { name: "Send", exact: true }).click();
      await prof.ui
        .locator(".room-message-body")
        .getByText("Reply appended at the bottom", { exact: true })
        .waitFor();
      const messages = (await api(prof.context, rooms + room.id + "/messages/"))
        .items;
      reply = messages.at(-1);
      assert.equal(reply.reply_to.id, message.id);
      assert.equal(messages.length, 2);
      await prof.ui
        .locator("#chat-message-" + reply.id)
        .getByRole("button", { name: /First ordinary message/ })
        .click();
      await until(() =>
        original.evaluate((el) => el.classList.contains("highlighted")),
      );
      await page.locator("#chat-message-" + reply.id).waitFor();
    },
  );
  await check(
    "mentions autocomplete, Pending navigation and per-recipient resolution",
    async () => {
      const input = prof.ui.locator("#room-message-input");
      await input.fill("@ali");
      await prof.ui.getByRole("option", { name: /alice/i }).click();
      await input.press("End");
      await input.pressSequentially("Please inspect the fit");
      await prof.ui.getByRole("button", { name: "Send", exact: true }).click();
      await until(
        async () =>
          (
            await api(
              alice.context,
              `papers/${pid}/pending/?kind=tagged_comment`,
            )
          ).total === 1,
      );
      await nav(page, "Pending").click();
      await page
        .locator(".action-item")
        .filter({ hasText: "Please inspect the fit" })
        .getByRole("button", { name: "Open discussion", exact: true })
        .click();
      const target = (
        await api(alice.context, rooms + room.id + "/messages/?tagged=1")
      ).items[0];
      const card = page.locator("#chat-message-" + target.id);
      await until(() =>
        card.evaluate((el) => el.classList.contains("highlighted")),
      );
      await card.getByRole("button", { name: /Mark addressed for/ }).click();
      await until(
        async () =>
          (
            await api(
              alice.context,
              `papers/${pid}/pending/?kind=tagged_comment`,
            )
          ).total === 0,
      );
      await page.getByLabel("Hide resolved requests", { exact: true }).check();
      await until(
        async () =>
          (await api(alice.context, "account/preferences/"))
            .hideResolvedGeneralConversations === true,
      );
    },
  );
  await check(
    "access request visible to everyone, member approval and automatic admission",
    async () => {
      await root.ui
        .getByLabel("Access request note (optional)")
        .fill("Please include me in this discussion.");
      await root.ui
        .getByRole("button", { name: "Request access", exact: true })
        .click();
      await root.ui
        .getByText("Your access request is pending.", { exact: false })
        .waitFor();
      for (const person of [alice, root, prof])
        assert.equal(
          (await api(person.context, `papers/${pid}/pending/?kind=room_access`))
            .total,
          1,
        );
      await nav(prof.ui, "Pending").click();
      await prof.ui
        .getByRole("button", { name: "Approve access", exact: true })
        .click();
      await until(
        async () => (await api(root.context, rooms + room.id + "/")).is_member,
      );
      await root.ui.locator("#room-message-input").waitFor();
      for (const person of [alice, root, prof])
        assert.equal(
          (await api(person.context, `papers/${pid}/pending/?kind=room_access`))
            .total,
          0,
        );
    },
  );
  await check(
    "attachment upload and authenticated download alongside messages",
    async () => {
      await selectRoom(page, "Methods lab");
      await page
        .locator(".chat-room-composer input[type=file]")
        .setInputFiles({
          name: "comparison.csv",
          mimeType: "text/csv",
          buffer: Buffer.from("method,error\na,0.2\n"),
        });
      await page
        .locator(".chat-room-composer .chat-file")
        .getByText("comparison.csv", { exact: true })
        .waitFor();
      await page.locator("#room-message-input").fill("Data for the comparison");
      await page.getByRole("button", { name: "Send", exact: true }).click();
      const link = page
        .locator(".room-message .chat-file")
        .filter({ hasText: "comparison.csv" });
      await link.waitFor();
      const url = await link.getAttribute("href");
      const r = await root.context.request.get(base + url);
      assert.equal(r.status(), 200);
      assert.equal(await r.text(), "method,error\na,0.2\n");
      const anonymous = await browser.newContext();
      assert.equal((await anonymous.request.get(base + url)).status(), 401);
      await anonymous.close();
    },
  );
  await check(
    "old mentions remain discoverable beyond latest page and jump expands target",
    async () => {
      await api(
        prof.context,
        rooms + room.id + "/messages/",
        "POST",
        { body: "@alice older request" },
        201,
      );
      for (let n = 0; n < 55; n++)
        await api(
          prof.context,
          rooms + room.id + "/messages/",
          "POST",
          { body: "Newer ordinary note " + n },
          201,
        );
      await selectRoom(page, "Methods lab");
      await page.getByLabel("Mentions for me", { exact: true }).check();
      await page
        .locator(".room-message-body")
        .getByText("@alice older request", { exact: true })
        .waitFor();
      assert.equal(await page.locator(".room-message").count(), 1);
      await page.getByLabel("Mentions for me", { exact: true }).uncheck();
      await page
        .getByRole("button", { name: "Load earlier messages" })
        .waitFor();
      await page.getByRole("button", { name: "Load earlier messages" }).click();
      await page.locator("#chat-message-" + message.id).waitFor();
    },
  );
  await check(
    "dark and narrow layouts retain room navigation without page overflow",
    async () => {
      await page.evaluate(
        () => (document.documentElement.dataset.theme = "dark"),
      );
      await page.screenshot({
        path: resolve(out, "room-chat-dark.png"),
        fullPage: true,
      });
      await page.setViewportSize({ width: 600, height: 850 });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth + 2,
        ),
      );
      await page.screenshot({
        path: resolve(out, "room-chat-narrow.png"),
        fullPage: true,
      });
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
    resolve(out, "room-chat-browser.json"),
    JSON.stringify(
      { passed: count, errors, contentHeadsUnchanged: true },
      null,
      2,
    ),
  );
  console.log(`${count} browser workflows passed`);
} catch (error) {
  if (page)
    await page
      .screenshot({
        path: resolve(out, "room-chat-failure.png"),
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
  writeFileSync(resolve(out, "room-chat-server.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
