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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-chat-scroll-"));
const out = resolve(app, "test-results");
mkdirSync(out, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_FRONTEND_ROOT: resolve(app, ".runtime/scroll-dist"),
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

  const alice = await user("alice");
  page = alice.ui;
  const pid = fixture.paper_ids[0],
    prefix = `papers/${pid}/`;
  const before = (await api(alice.context, prefix + "branches/")).map((b) => [
    b.name,
    b.head,
  ]);
  const room = await api(
    alice.context,
    prefix + "rooms/",
    "POST",
    {
      title: "Scroll regression",
      description: "Synthetic scroll tests",
      member_ids: [],
    },
    201,
  );
  const roomPath = prefix + `rooms/${room.id}/`;
  const seeded = JSON.parse(
    execFileSync(
      python,
      [
        "manage.py",
        "shell",
        "-c",
        `
import json, uuid
from django.contrib.auth import get_user_model
from django.utils import timezone
from workspace.models import RoomMessage, Agent, AgentService, ChatConversation, ChatMessage
user=get_user_model().objects.get(username='alice')
actor={'kind':'human','owner_id':str(user.pk),'username':'alice','label':'alice'}
messages=[RoomMessage(room_id='${room.id}',sequence=i,body=f'History message {i:03d}'+chr(10)+'A synthetic paragraph for checking the reading position.',actor=actor) for i in range(1,131)]
RoomMessage.objects.bulk_create(messages)
RoomMessage.objects.filter(pk=messages[-1].pk).update(reply_to=messages[0])
agent=Agent.objects.filter(owner=user,active=True).first()
service=AgentService.objects.create(agent=agent,provider='codex',label='Synthetic scroll service',machine='test',working_directory='/tmp',instance=uuid.uuid4(),runtime_ready=True,last_seen=timezone.now())
chat=ChatConversation.objects.create(paper_id='${pid}',owner=user,service=service,title='Scroll test chat',branch='master',session_id=str(uuid.uuid4()),creation_hash='fixture')
ChatMessage.objects.bulk_create([ChatMessage(conversation=chat,role='assistant',body=f'Agent history {i:03d}'+chr(10)+'Synthetic response for scroll verification.',event_id=uuid.uuid4()) for i in range(1,81)])
print(json.dumps({'first':str(messages[0].id),'chat':str(chat.id)}))
`,
      ],
      { cwd: app, env, encoding: "utf8" },
    )
      .trim()
      .split("\n")
      .at(-1),
  );
  await page
    .locator(".sidebar nav")
    .getByRole("button", { name: /^Chat(?:\s|$)/ })
    .click();
  await page
    .locator(".chat-room-entry")
    .filter({ hasText: room.title })
    .click();
  const stream = page.locator(".chat-message-stream"),
    input = page.locator("#room-message-input");
  const settle = () =>
    page.evaluate(
      () =>
        new Promise((r) =>
          requestAnimationFrame(() => requestAnimationFrame(r)),
        ),
    );
  const atBottom = (locator) =>
    locator.evaluate(
      (el) => el.scrollHeight - el.clientHeight - el.scrollTop <= 8,
    );
  const scrollTo = async (locator, fraction) => {
    await locator.evaluate((el, f) => {
      el.scrollTop = (el.scrollHeight - el.clientHeight) * f;
      el.dispatchEvent(new Event("scroll"));
    }, fraction);
    await settle();
  };
  const position = (locator) =>
    locator.evaluate((el) => {
      const top = el.getBoundingClientRect().top;
      const row = [...el.querySelectorAll("article")].find(
        (row) => row.getBoundingClientRect().top >= top,
      );
      return {
        top: el.scrollTop,
        id: row?.id || row?.textContent,
        offset: row?.getBoundingClientRect().top - top,
      };
    });
  const unchanged = async (locator, saved) => {
    await settle();
    const now = await position(locator);
    assert.equal(now.id, saved.id, "visible message changed");
    assert.ok(
      Math.abs(now.top - saved.top) <= 2,
      `scroll moved from ${saved.top} to ${now.top}`,
    );
    assert.ok(
      Math.abs(now.offset - saved.offset) <= 2,
      "visible message shifted",
    );
  };
  const send = async (body) => {
    await input.fill(body);
    await input.press("Enter");
    await until(
      async () =>
        (await input.inputValue()) === "" && (await input.isEnabled()),
    );
    await settle();
  };
  await page
    .getByText("History message 130", { exact: false })
    .first()
    .waitFor();
  await until(() => atBottom(stream));
  await check("room send follows the bottom after rendering", async () => {
    await send("Sent from bottom");
    await until(() => atBottom(stream));
    assert.equal(await stream.locator(".room-message").count(), 51);
  });
  await check(
    "typing and sending while scrolled up preserve the visible message",
    async () => {
      await scrollTo(stream, 0.45);
      const saved = await position(stream);
      await input.fill("Sent while reading history");
      await unchanged(stream, saved);
      await input.press("Enter");
      await until(
        async () =>
          (await input.isEnabled()) && (await input.inputValue()) === "",
      );
      await unchanged(stream, saved);
    },
  );
  await check("loaded earlier history is retained when sending", async () => {
    await page
      .getByRole("button", { name: "Load earlier messages", exact: true })
      .click();
    await until(async () => await input.isEnabled());
    await page
      .getByRole("button", { name: "Load earlier messages", exact: true })
      .click();
    await page.locator("#chat-message-" + seeded.first).waitFor();
    await until(async () => await input.isEnabled());
    await scrollTo(stream, 0.15);
    const saved = await position(stream);
    const count = await stream.locator(".room-message").count();
    await send("Sent with older history loaded");
    await unchanged(stream, saved);
    assert.equal(await stream.locator(".room-message").count(), count + 1);
    assert.equal(
      await page.locator("#chat-message-" + seeded.first).count(),
      1,
    );
  });
  await check("scrolling up during a delayed send is respected", async () => {
    await scrollTo(stream, 1);
    let release,
      intercepted = false;
    const held = new Promise((r) => (release = r));
    const handler = async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      intercepted = true;
      await held;
      await route.continue();
    };
    await page.route("**/api/" + roomPath + "messages/**", handler);
    try {
      await input.fill("Delayed send");
      await input.press("Enter");
      await until(async () => intercepted);
      await scrollTo(stream, 0.3);
      const saved = await position(stream);
      release();
      await until(
        async () =>
          (await input.isEnabled()) && (await input.inputValue()) === "",
      );
      await unchanged(stream, saved);
    } finally {
      release();
      await page.unroute("**/api/" + roomPath + "messages/**", handler);
    }
  });
  await check(
    "failed sends retain the composer and reading position",
    async () => {
      const saved = await position(stream);
      const handler = (route) =>
        route.request().method() === "POST"
          ? route.fulfill({
              status: 503,
              contentType: "application/json",
              body: JSON.stringify({ detail: "Synthetic send failure" }),
            })
          : route.continue();
      await page.route("**/api/" + roomPath + "messages/**", handler);
      try {
        await input.fill("Keep this unsent message");
        await input.press("Enter");
        await page
          .getByText("Synthetic send failure", { exact: true })
          .waitFor();
        await until(async () => await input.isEnabled());
        await unchanged(stream, saved);
        assert.equal(await input.inputValue(), "Keep this unsent message");
      } finally {
        await page.unroute("**/api/" + roomPath + "messages/**", handler);
        await input.fill("");
      }
    },
  );
  await check(
    "incoming messages follow the bottom but preserve a scrolled-up view",
    async () => {
      await scrollTo(stream, 1);
      const incoming = await api(
        alice.context,
        roomPath + "messages/",
        "POST",
        { body: "Incoming at bottom" },
        201,
      );
      await page.locator("#chat-message-" + incoming.id).waitFor();
      await until(() => atBottom(stream));
      await scrollTo(stream, 0.35);
      const saved = await position(stream);
      const next = await api(
        alice.context,
        roomPath + "messages/",
        "POST",
        { body: "Incoming while reading" },
        201,
      );
      await page.locator("#chat-message-" + next.id).waitFor();
      await unchanged(stream, saved);
    },
  );
  await check(
    "a separate historical window does not jump or skip messages on send",
    async () => {
      // Reload the room to discard the older loaded page, then follow a quote to message1.
      await page
        .locator(".sidebar nav")
        .getByRole("button", { name: /^Paper$/ })
        .click();
      await page
        .locator(".sidebar nav")
        .getByRole("button", { name: /^Chat(?:\s|$)/ })
        .click();
      await page
        .locator(".chat-room-entry")
        .filter({ hasText: room.title })
        .click();
      await stream.getByRole("button", { name: /History message 001/ }).click();
      await page.locator("#chat-message-" + seeded.first).waitFor();
      await until(async () => await input.isEnabled());
      await scrollTo(stream, 0.2);
      const saved = await position(stream),
        count = await stream.locator(".room-message").count();
      await send("Sent from separate history window");
      await unchanged(stream, saved);
      assert.equal(await stream.locator(".room-message").count(), count);
      await page.getByRole("button", { name: /Jump to latest/ }).click();
      await stream
        .getByText("Sent from separate history window", { exact: true })
        .waitFor();
      await until(() => atBottom(stream));
    },
  );
  await check(
    "Agent chat follows the bottom and preserves history on send",
    async () => {
      await page.evaluate(
        (id) =>
          window.dispatchEvent(
            new CustomEvent("papertrail-open-chat", { detail: { id } }),
          ),
        seeded.chat,
      );
      const chat = page.locator(".chat-messages"),
        composer = page.getByRole("textbox", { name: "Message your agent" });
      await chat.getByText("Agent history 080", { exact: false }).waitFor();
      await until(() => atBottom(chat));
      await composer.fill("Agent send at bottom");
      await page
        .getByRole("button", { name: "Send message", exact: true })
        .click();
      await chat.getByText("Agent send at bottom", { exact: true }).waitFor();
      await until(() => atBottom(chat));
      await scrollTo(chat, 0.4);
      const saved = await position(chat);
      await composer.fill("Agent send while reading");
      await unchanged(chat, saved);
      await page
        .getByRole("button", { name: "Send message", exact: true })
        .click();
      await chat
        .getByText("Agent send while reading", { exact: true })
        .waitFor();
      await unchanged(chat, saved);
      await page.screenshot({
        path: resolve(out, "chat-scroll-browser.png"),
        fullPage: true,
      });
    },
  );
  assert.deepEqual(
    (await api(alice.context, prefix + "branches/")).map((b) => [
      b.name,
      b.head,
    ]),
    before,
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(out, "chat-scroll-browser.json"),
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
        path: resolve(out, "chat-scroll-failure.png"),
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
  writeFileSync(resolve(out, "chat-scroll-server.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
