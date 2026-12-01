import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import {
  readFileSync,
  writeFileSync,
  mkdtempSync,
  mkdirSync,
  symlinkSync,
  rmSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
process.env.PLAYWRIGHT_BROWSERS_PATH ||= resolve(app, ".runtime/browsers");
const { chromium } = await import("playwright");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-chat-browser-"));
const output = resolve(app, "test-results");
mkdirSync(output, { recursive: true });
const python = resolve(app, ".venv/bin/python");
const latexRoot = resolve(runtime, "latex");
mkdirSync(latexRoot);
for (const name of ["bin", "cache"])
  symlinkSync(resolve(app, ".runtime/latex", name), resolve(latexRoot, name));
const env = {
  ...process.env,
  PAPER_RUNTIME: runtime,
  PAPER_LATEX_ROOT: latexRoot,
  PAPER_PRODUCTION: "0",
  PAPER_DEMO_LOGIN: "1",
  PAPER_FRONTEND_ROOT: resolve(app, ".runtime/chat-dist"),
};
delete env.PGDATABASE;
let browser,
  server,
  page,
  log = "",
  count = 0;
const errors = [];
async function until(fn, label = "condition") {
  for (let i = 0; i < 120; i++) {
    if (await fn()) return;
    await new Promise((r) => setTimeout(r, 150));
  }
  throw Error("Timed out: " + label);
}
async function check(label, fn) {
  if (process.env.PAPER_BROWSER_ONLY && !label.includes(process.env.PAPER_BROWSER_ONLY)) return;
  if (process.env.PAPER_BROWSER_SKIP && label.includes(process.env.PAPER_BROWSER_SKIP)) return;
  await fn();
  count++;
  console.log("PASS " + label);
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
    viewport: { width: 1440, height: 1100 },
  });
  async function api(
    path,
    method = "GET",
    body,
    status = 200,
    token = "",
    identity = crypto.randomUUID(),
  ) {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await context.request.fetch(base + "/api/" + path, {
      method,
      headers: {
        "X-CSRFToken": csrf,
        "Idempotency-Key": identity,
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
      data: body,
    });
    const value = await response.json();
    assert.equal(response.status(), status, JSON.stringify(value));
    return value;
  }
  await api("login/", "POST", { username: "root", password: fixture.root });
  const pid = fixture.paper_ids[0],
    prefix = `papers/${pid}/`;
  const agent = await api(
    "agents/",
    "POST",
    { name: "Browser research agent", paper_ids: [pid] },
    201,
  );
  const instance = crypto.randomUUID(),
    service = crypto.randomUUID();
  const registration = {
    id: service,
    instance,
    provider: "codex",
    label: "Test workstation",
    machine: "test-machine",
    working_directory: "/research",
    runtime_ready: true,
  };
  const heartbeat = setInterval(() => {
    void api(
      `chat/services/${service}/`,
      "POST",
      { instance, runtime_ready: true },
      200,
      agent.token,
    ).catch(() => {});
  }, 5000);
  let chat, job;
  async function claim() {
    return (
      await api(
        `chat/services/${service}/claim/`,
        "POST",
        { instance },
        200,
        agent.token,
      )
    ).job;
  }
  async function event(action, updates = {}, status = 200) {
    return api(
      `chat/jobs/${job.id}/`,
      "POST",
      {
        instance,
        claim: job.claim,
        action,
        event_id: crypto.randomUUID(),
        ...updates,
      },
      status,
      agent.token,
    );
  }
  try {
    await api("chat/services/", "POST", registration, 201, agent.token);
    page = await context.newPage();
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(base);
    await page.locator("#paper-switch").selectOption(pid);
    await check(
      "new chat lists the connected service and initializes a native session",
      async () => {
        await page
          .getByRole("button", { name: "Open private agent chat" })
          .click();
        await page.getByText("Test workstation", { exact: true }).waitFor();
        await page
          .getByRole("button", { name: "New chat", exact: true })
          .click();
        await page.getByLabel("Conversation title").waitFor();
        chat = (await api(prefix + "chat/")).items[0];
        job = await claim();
        assert.equal(job.kind, "initialize");
        const session = crypto.randomUUID();
        await event("session", { session_id: session });
        await event("complete", { body: "Ready" });
        await until(
          async () =>
            await page.getByLabel("Copy Agent session ID").isEnabled(),
        );
        assert.equal(await page.getByLabel("Copy Chat ID").isVisible(), true);
        assert.match(
          await page.locator(".chat-conversation-info").innerText(),
          new RegExp(session),
        );
      },
    );
    await check(
      "closing and reopening keeps the composer; approval is explicit and chat-only",
      async () => {
        await page
          .getByLabel("Message your agent")
          .fill("Run the comparison, then prepare a review.");
        await page.getByLabel("Close agent chat").click();
        await page.getByLabel("Open private agent chat").click();
        assert.equal(
          await page.getByLabel("Message your agent").inputValue(),
          "Run the comparison, then prepare a review.",
        );
        const composer = page.getByLabel("Message your agent");
        await composer.focus();
        await composer.press("Tab");
        assert.equal(
          await page
            .getByLabel("Send message", { exact: true })
            .evaluate((el) => el === document.activeElement),
          true,
        );
        await page.keyboard.press("Shift+Tab");
        assert.equal(
          await composer.evaluate((el) => el === document.activeElement),
          true,
        );
        await composer.press("Tab");
        await page.keyboard.press("Enter");
        await until(async () => !!(job = await claim()));
        assert.equal(job.review_first, true);
        await event(
          "approval",
          {
            runtime_id: "command-1",
            kind: "permission",
            payload: {
              command: "python compare.py",
              cwd: "/research",
              reason: "Generate the comparison",
            },
          },
          201,
        );
        await page
          .getByRole("button", { name: "Allow once", exact: true })
          .click();
        assert.equal((await event("status")).approvals[0].status, "allow");
        await event("progress", { detail: "Preparing results" });
        await event(
          "approval",
          {
            runtime_id: "mcp-consent-1",
            kind: "permission",
            payload: {
              method: "mcpServer/elicitation/request",
              mode: "form",
              serverName: "papertrail",
              message: "Allow Papertrail to read the current paper?",
              requestedSchema: { type: "object", properties: {} },
            },
          },
          201,
        );
        await page
          .getByText("Allow Papertrail to read the current paper?", {
            exact: true,
          })
          .waitFor();
        await page
          .getByRole("button", { name: "Allow once", exact: true })
          .click();
        assert.equal(
          (await event("status")).approvals
            .filter((a) => a.kind === "permission")
            .at(-1).status,
          "allow",
        );
        await event("progress", { detail: "Reading paper" });
        await event(
          "approval",
          {
            runtime_id: "question-1",
            kind: "input",
            payload: {
              questions: [
                { id: "dataset", question: "Which dataset should I use?" },
              ],
            },
          },
          201,
        );
        await page.getByPlaceholder("Your answer").fill("Dataset B");
        await page
          .getByRole("button", { name: "Send answer", exact: true })
          .click();
        assert.equal(
          (await event("status")).approvals.find((a) => a.kind === "input")
            .answer.dataset,
          "Dataset B",
        );
        const exchange = page.locator(".chat-message").filter({ hasText: "Which dataset should I use?" });
        await exchange.waitFor();
        assert.equal(await exchange.count(), 1);
        assert.match(await exchange.innerText(), /Your answer:\s+Dataset B/);
        assert.equal(await page.getByRole("button", { name: "Send answer", exact: true }).count(), 0);
        await page.getByLabel("Close agent chat").click();
        await page.getByLabel("Open private agent chat").click();
        assert.match(await exchange.innerText(), /Which dataset should I use\?/);
        await page.reload();
        await page.locator("#paper-switch").selectOption(pid);
        await page.getByLabel("Open private agent chat").click();
        await exchange.waitFor();
        assert.equal(await exchange.count(), 1);
        assert.match(await exchange.innerText(), /Dataset B/);
        await event("complete", { body: "Comparison is ready for review." });
        await page
          .getByText("Comparison is ready for review.", { exact: true })
          .waitFor();
      },
    );
    await check(
      "Stop remains visible for queued, running and waiting requests and preserves the composer",
      async () => {
        for (const state of [
          "queued",
          "running",
          "waiting_approval",
          "waiting_input",
        ]) {
          await page
            .getByLabel("Message your agent")
            .fill(`Stop example: ${state}`);
          await page.getByLabel("Send message", { exact: true }).click();
          if (state === "queued") {
            await until(async () => {
              job = (await api(prefix + `chat/${chat.id}/`)).job;
              return job?.status === "queued";
            });
          } else {
            await until(async () => !!(job = await claim()));
            if (state.startsWith("waiting"))
              await event(
                "approval",
                {
                  runtime_id: `stop-${state}`,
                  kind: state === "waiting_input" ? "input" : "permission",
                  payload:
                    state === "waiting_input"
                      ? {
                          questions: [
                            { id: "choice", question: "Which input?" },
                          ],
                        }
                      : { message: "Allow this test action?" },
                },
                201,
              );
          }
          await page
            .getByLabel("Message your agent")
            .fill("Keep this unsent message");
          const stop = page.getByRole("button", {
            name: "Stop current request",
            exact: true,
          });
          await stop.waitFor();
          await page.locator(".chat-messages").evaluate((el) => {
            el.scrollTop = 0;
          });
          const bounds = await stop.boundingBox();
          assert.ok(
            bounds && bounds.y >= 0 && bounds.y + bounds.height <= 1100,
          );
          await stop.click();
          await until(
            async () =>
              (await api(prefix + `chat/${chat.id}/`)).jobs.find(
                (j) => j.id === job.id,
              )?.status === "cancelled",
          );
          await stop.waitFor({ state: "hidden" });
          assert.equal(
            await page.getByLabel("Message your agent").inputValue(),
            "Keep this unsent message",
          );
          if (state !== "queued") {
            await api("capabilities/", "GET", undefined, 401, job.token);
            const stopped = await event("status");
            assert.ok(stopped.approvals.every((a) => a.status !== "pending"));
            await event("release");
          }
        }
        await page.getByLabel("Message your agent").fill("");
      },
    );
    await check(
      "commit permission defaults off and is saved per agent in account preferences",
      async () => {
        const required = page.getByRole("checkbox", {
          name: "Human review required",
          exact: true,
        });
        assert.equal(await required.isChecked(), true);
        assert.equal(await required.isDisabled(), true);
        await page.getByLabel("Close agent chat").click();
        async function permissions() {
          await page
            .getByRole("button", {
              name: "Account & agents · Preferences",
              exact: true,
            })
            .click();
          const row = page
            .locator(".agent-row")
            .filter({ hasText: "Browser research agent" });
          await row
            .getByRole("button", { name: "Permissions", exact: true })
            .click();
          return row;
        }
        const row = await permissions();
        const grant = row.getByRole("checkbox", {
          name: "Allow this agent to commit without human approval",
          exact: true,
        });
        assert.equal(await grant.isChecked(), false);
        await grant.check();
        await row
          .getByRole("button", { name: "Save permissions", exact: true })
          .click();
        await until(
          async () =>
            (await api(`agents/${agent.id}/permissions/`)).permissions
              .publish === "allowed",
        );
        await page
          .getByRole("dialog", { name: "Account & agents", exact: true })
          .getByRole("button", { name: "Close", exact: true })
          .click();
        const reopened = await permissions();
        assert.equal(
          await reopened
            .getByRole("checkbox", {
              name: "Allow this agent to commit without human approval",
              exact: true,
            })
            .isChecked(),
          true,
        );
        await page.screenshot({
          path: resolve(output, "agent-commit-preference.png"),
          fullPage: true,
        });
        await page
          .getByRole("dialog", { name: "Account & agents", exact: true })
          .getByRole("button", { name: "Close", exact: true })
          .click();
        await page.getByLabel("Open private agent chat").click();
        await until(async () =>
          page
            .getByRole("checkbox", {
              name: "Review before committing",
              exact: true,
            })
            .isEnabled(),
        );
      },
    );
    await check(
      "human manual/idle previews stay gray through refresh and preserve original-color choice",
      async () => {
        await api("account/preferences/", "PATCH", { darkMode: true, originalPaperColors: false });
        await page.addInitScript(() => {
          window.pdfFrameAudit = { samples: 0, whiteFrames: 0, enabled: true };
          const audit = () => {
            if (window.pdfFrameAudit.enabled) {
              for (const canvas of document.querySelectorAll(".paper-editor-overlay .pdf-page-surface canvas")) {
                if (getComputedStyle(canvas).visibility !== "visible" || !canvas.width || !canvas.height) continue;
                const rgba = canvas.getContext("2d").getImageData(2, 2, 1, 1).data;
                window.pdfFrameAudit.samples++;
                if (rgba[3] > 240 && rgba[0] > 225 && rgba[1] > 225 && rgba[2] > 225)
                  window.pdfFrameAudit.whiteFrames++;
              }
            }
            requestAnimationFrame(audit);
          };
          requestAnimationFrame(audit);
        });
        await page.reload();
        await page.locator("#paper-switch").selectOption(pid);
        await page.getByLabel("Open private agent chat").click();
        await page.getByRole("button", { name: "Edit paper", exact: true }).click();
        const editor = page.getByRole("dialog", { name: "Edit paper", exact: true });
        const source = editor.getByLabel("Manuscript text", { exact: true });
        await source.waitFor();
        const switchLatex = editor.getByRole("button", { name: "Switch to LaTeX", exact: true });
        if (await switchLatex.count()) await switchLatex.click();
        const continuous = editor.getByRole("checkbox", { name: /Continuous.*preview/ });
        await continuous.uncheck();
        const heads = await api(prefix + "branches/");
        const manuscript = "\\documentclass{article}\n\\begin{document}\nManual baseline.\n\\end{document}\n";
        async function expectPdf(text) {
          await editor.getByText("Matches this draft", { exact: true }).waitFor();
          await editor.locator(".editor-preview canvas").waitFor();
          await editor.getByLabel("Search manuscript", { exact: true }).fill(text);
          await editor.getByRole("button", { name: "Find", exact: true }).click();
          await editor.getByText("Match on page 1", { exact: true }).waitFor();
        }
        await source.fill(manuscript);
        await editor.getByRole("button", { name: "Compile preview", exact: true }).click();
        await expectPdf("Manual baseline");
        await source.fill(manuscript.replace("Manual baseline", "Manual updated wording"));
        await editor.getByRole("button", { name: "Compile preview", exact: true }).click();
        await expectPdf("Manual updated wording");
        await continuous.check();
        await source.fill(manuscript.replace("Manual baseline", "Human idle update"));
        await expectPdf("Human idle update");
        const goodPdf = await editor.getByLabel("Download manuscript", { exact: true }).getAttribute("href");
        const broken = "\\textbf{\\textit{\\begin{itemize}\n\\item \n\\end{itemize}}}" + manuscript;
        await source.fill(broken);
        const failed = editor.locator(".preview-compile-error");
        await failed.getByText("Preview not updated", { exact: true }).waitFor();
        assert.match(await failed.innerText(), /last successful preview/);
        await failed.getByText("Compiler details", { exact: true }).click();
        assert.match(await failed.locator("pre").innerText(), /Missing \\begin\{document\}/);
        await editor.getByText("Compilation failed · preview not updated", { exact: true }).waitFor();
        assert.equal(await editor.getByLabel("Download manuscript", { exact: true }).getAttribute("href"), goodPdf);
        await source.fill(manuscript.replace("Manual baseline", "Human recovery after error"));
        await expectPdf("Human recovery after error");
        assert.equal(await failed.count(), 0);
        const audit = await page.evaluate(() => window.pdfFrameAudit);
        assert.ok(audit.samples > 10, "Monitor multiple frames across PDF recompilation");
        assert.equal(audit.whiteFrames, 0, "Gray reading mode must never expose a white PDF frame");
        await page.evaluate(() => { window.pdfFrameAudit.enabled = false; });
        const colors = editor.getByRole("checkbox", { name: "Original page colors", exact: true });
        async function paperPixel(gray) {
          await until(async () => editor.locator(".editor-preview canvas").evaluate((canvas, gray) => {
            if (getComputedStyle(canvas).visibility !== "visible" || !canvas.width) return false;
            const rgba = canvas.getContext("2d").getImageData(2, 2, 1, 1).data;
            return gray ? rgba[0] < 100 && rgba[1] < 100 && rgba[2] < 100 && rgba[3] === 255
              : rgba[0] > 240 && rgba[1] > 240 && rgba[2] > 240 && rgba[3] === 255;
          }, gray));
        }
        await colors.check();
        await paperPixel(false);
        await colors.uncheck();
        await paperPixel(true);
        assert.equal((await api("account/preferences/")).originalPaperColors, false);
        await page.screenshot({ path: resolve(output, "pdf-gray-refresh.png"), fullPage: true });
        assert.deepEqual(await api(prefix + "branches/"), heads);
        await continuous.uncheck();
        await editor.getByRole("button", { name: "Cancel", exact: true }).click();
        await editor.getByRole("button", { name: "Discard draft", exact: true }).click();
        await editor.waitFor({ state: "hidden" });
      },
    );
    await check(
      "agent reads latest paper buffer, updates it without committing, and supports undo",
      async () => {
        await page
          .getByRole("button", { name: "Edit paper", exact: true })
          .click();
        const source = page.getByLabel("Manuscript text", { exact: true });
        await source.waitFor();
        const switchLatex = page.getByRole("button", { name: "Switch to LaTeX", exact: true });
        if (await switchLatex.count()) await switchLatex.click();
        await page
          .getByRole("checkbox", { name: /Continuous.*preview/ })
          .uncheck();
        const broken =
          "\\documentclass{article}\n\\begin{document}\n\\textbf{Human draft context\n\\end{document}\n";
        await source.fill(broken);
        await page
          .getByRole("button", { name: "Compile preview", exact: true })
          .click();
        await page
          .getByRole("alert")
          .filter({ hasText: "LaTeX compile failed" })
          .waitFor();
        await page
          .getByLabel("Message your agent")
          .fill("Fix this draft, keep it unpublished.");
        await page.getByLabel("Send message", { exact: true }).click();
        await until(async () => !!(job = await claim()));
        assert.ok(job.context.draft_id);
        const path = prefix + `drafts/${job.context.draft_id}/`;
        const draft = await api(path, "GET", undefined, 200, job.token);
        assert.match(draft.payload.document.body, /Human draft context/);
        assert.match(draft.payload.compile_error, /LaTeX compile failed/);
        const heads = await api(prefix + "branches/");
        const payload = structuredClone(draft.payload);
        const corrected =
          payload.document.body.replace(
            "{Human draft context\n",
            "{Human draft context}\n",
          ) + "\n% Agent fixed this buffer\n";
        payload.document = {
          body: corrected,
          title: payload.document.title,
          format: payload.document.format,
        };
        payload.compile_error = "";
        const rendered = page.waitForResponse(
          (response) =>
            response.url().endsWith("/edit/preview/") &&
            response.request().method() === "POST" &&
            response.request().postDataJSON().document.body === corrected,
        );
        await api(
          path,
          "PATCH",
          { expected_revision: draft.revision, payload },
          200,
          job.token,
        );
        await until(async () =>
          (await source.inputValue()).includes("Agent fixed this buffer"),
        );
        assert.equal((await rendered).status(), 200);
        await page.getByText("Matches this draft", { exact: true }).waitFor();
        assert.equal(await source.inputValue(), corrected);
        assert.equal(
          await page
            .getByRole("button", { name: "Use incoming draft", exact: true })
            .count(),
          0,
        );
        assert.deepEqual(await api(prefix + "branches/"), heads);
        const paperEditor = page.getByRole("dialog", { name: "Edit paper", exact: true });
        async function expectCurrentPdf(text) {
          await paperEditor.getByText("Matches this draft", { exact: true }).waitFor();
          await paperEditor.locator(".editor-preview canvas").waitFor();
          await paperEditor.getByLabel("Search manuscript", { exact: true }).fill(text);
          await paperEditor.getByRole("button", { name: "Find", exact: true }).click();
          await paperEditor.getByText("Match on page 1", { exact: true }).waitFor();
        }
        await expectCurrentPdf("Human draft context");
        const humanManual = corrected.replace("Human draft context", "Human edit after agent repair");
        await source.fill(humanManual);
        await paperEditor.getByRole("button", { name: "Compile preview", exact: true }).click();
        await expectCurrentPdf("Human edit after agent repair");
        await paperEditor.getByRole("checkbox", { name: /Continuous.*preview/ }).check();
        await source.fill(corrected.replace("Human draft context", "Continuous human edit after repair"));
        await expectCurrentPdf("Continuous human edit after repair");
        await source.fill(corrected);
        await expectCurrentPdf("Human draft context");
        await paperEditor.getByRole("checkbox", { name: /Continuous.*preview/ }).uncheck();
        await page
          .getByRole("button", { name: "View agent changes", exact: true })
          .click();
        assert.match(
          await page.locator(".chat-draft-diff").innerText(),
          /Agent fixed this buffer/,
        );
        await page
          .getByRole("button", { name: "Undo agent changes", exact: true })
          .click();
        await until(
          async () =>
            !(await source.inputValue()).includes("Agent fixed this buffer"),
        );
        await event("complete", {
          body: "Draft updated; awaiting your edits.",
        });
      },
    );
    await check(
      "concurrent incoming edits never overwrite new typing; user chooses the buffer",
      async () => {
        const source = page.getByLabel("Manuscript text", { exact: true });
        await page
          .getByLabel("Message your agent")
          .fill("Try the alternate wording.");
        await page.getByLabel("Send message", { exact: true }).click();
        await until(async () => !!(job = await claim()));
        const path = prefix + `drafts/${job.context.draft_id}/`;
        // Install the clock before reading the revision: clock installation can
        // deliver an already scheduled autosave from the previous interaction.
        await page.clock.install();
        await page.clock.pauseAt(new Date());
        const draft = await api(path, "GET", undefined, 200, job.token),
          payload = structuredClone(draft.payload);
        payload.document.body += "\n% Concurrent agent wording\n";
        // Freeze browser polling and autosave while both buffers change, then
        // release them together to exercise the real comparison controls.
        await source.fill(
          (await source.inputValue()) + "\n% Unsaved human wording\n",
        );
        await api(
          path,
          "PATCH",
          { expected_revision: draft.revision, payload },
          200,
          job.token,
        );
        await page.clock.resume();
        await page
          .getByRole("button", { name: "Keep my edits", exact: true })
          .waitFor();
        assert.match(await source.inputValue(), /Unsaved human wording/);
        await page
          .getByRole("button", { name: "Keep my edits", exact: true })
          .click();
        await until(
          async () =>
            !(await page
              .getByRole("button", { name: "Keep my edits", exact: true })
              .count()),
        );
        assert.doesNotMatch(
          await source.inputValue(),
          /Concurrent agent wording/,
        );
        await event("complete", { body: "Comparison resolved." });
        await page.getByRole("button", { name: "Cancel", exact: true }).click();
        const discard = page.getByRole("button", {
          name: "Discard draft",
          exact: true,
        });
        if (await discard.count()) await discard.click();
        await page
          .getByRole("button", { name: "Edit paper", exact: true })
          .waitFor();
      },
    );
    await check(
      "an agent adds a table to an unfinished experiment without publishing it",
      async () => {
        await page
          .locator(".sidebar nav")
          .getByRole("button", { name: /^Experiments/ })
          .click();
        await page
          .getByRole("button", { name: "Add experiment", exact: true })
          .click();
        const form = page.getByRole("dialog", {
          name: "Add experiment",
          exact: true,
        });
        await form
          .getByLabel("Title", { exact: true })
          .fill("Draft comparison");
        await page
          .getByLabel("Message your agent")
          .fill("Add a table to this unfinished experiment.");
        await page.getByLabel("Send message", { exact: true }).click();
        await until(async () => !!(job = await claim()));
        assert.equal(job.context.draft_kind, "experiment");
        const path = prefix + `drafts/${job.context.draft_id}/`,
          draft = await api(path, "GET", undefined, 200, job.token);
        const payload = structuredClone(draft.payload);
        payload.fields.summary = "Agent added draft measurements.";
        payload.evidence.subsections = [
          {
            id: crypto.randomUUID(),
            title: "Draft measurements",
            explanation: "Example inputs only",
            charts: [],
            tables: [
              {
                id: crypto.randomUUID(),
                title: "Two results",
                explanation: "A table in the current form.",
                reproduction_id: "",
                source: null,
                columns: [
                  { name: "Run", unit: "" },
                  { name: "Score", unit: "" },
                ],
                rows: [
                  ["A", "0.8"],
                  ["B", "0.9"],
                ],
              },
            ],
          },
        ];
        await api(
          path,
          "PATCH",
          { expected_revision: draft.revision, payload },
          200,
          job.token,
        );
        await until(
          async () =>
            (await form.getByLabel("Summary", { exact: true }).inputValue()) ===
            "Agent added draft measurements.",
        );
        await form
          .getByRole("button", { name: "Edit subsection", exact: true })
          .click();
        assert.ok(
          await form
            .locator("input")
            .evaluateAll((items) =>
              items.some((item) => item.value === "Two results"),
            ),
        );
        await form
          .getByLabel("Research question or narrative evidence")
          .fill("Compare the two example runs.");
        await form
          .getByRole("button", { name: "Save to workspace", exact: true })
          .click();
        await form
          .getByText(
            "Wait for the agent to finish this draft, or cancel its task in chat before saving.",
            { exact: true },
          )
          .waitFor();
        await event("complete", { body: "Table added to the draft." });
        await form
          .getByRole("button", { name: "Save to workspace", exact: true })
          .click();
        await form.waitFor({ state: "hidden" });
        await page
          .getByRole("heading", { name: "Draft comparison", exact: true })
          .waitFor();
      },
    );
    await check(
      "a direct grouped publication refreshes the current page automatically",
      async () => {
        await page
          .getByRole("checkbox", {
            name: "Review before committing",
            exact: true,
          })
          .uncheck();
        await page
          .getByLabel("Message your agent")
          .fill("Publish the combined paper and experiment update.");
        await page.getByLabel("Send message", { exact: true }).click();
        await until(async () => !!(job = await claim()));
        assert.equal(job.review_first, false);
        let proposal = await api(
          prefix + "staging/",
          "POST",
          {
            title: "Combined update",
            branch: job.context.branch,
            expected_head: job.context.base_commit,
            review_first: false,
          },
          201,
          job.token,
        );
        proposal = await api(
          prefix + `staging/${proposal.id}/`,
          "POST",
          {
            action: "save",
            expected_revision: proposal.revision,
            commands: [
              {
                type: "paper",
                document: {
                  format: "markdown",
                  title: "Updated through private chat",
                  body: "## Results\nThe comparison is retained.",
                },
              },
              {
                type: "experiment",
                title: "Published comparison",
                question: "How do A and B compare?",
              },
            ],
          },
          200,
          job.token,
        );
        await api(
          prefix + `staging/${proposal.id}/`,
          "POST",
          {
            action: "publish",
            expected_revision: proposal.revision,
            expected_head: proposal.target_commit,
            confirmed: true,
            note: "Combined update",
          },
          200,
          job.token,
        );
        await event("complete", { body: "Published the combined update." });
        await page
          .getByRole("heading", {
            name: "Updated through private chat",
            exact: true,
          })
          .waitFor();
        await page
          .getByRole("heading", { name: "Published comparison", exact: true })
          .waitFor();
      },
    );
    await check(
      "chat remains interactive inside staging and uses the selected proposal",
      async () => {
        const head = (await api(prefix + "branches/")).find(
          (b) => b.name === "master",
        ).head;
        let proposal = await api(
          prefix + "staging/",
          "POST",
          {
            title: "Staging chat check",
            branch: "master",
            expected_head: head,
            review_first: true,
          },
          201,
        );
        await page.goto(base + `/?paper=${pid}&staging=${proposal.id}`);
        await page.locator(".staging-dialog[open]").waitFor();
        await page.getByLabel("Open private agent chat").click();
        await page
          .getByLabel("Message your agent")
          .fill("Help with this proposal.");
        await page.getByLabel("Send message", { exact: true }).click();
        await until(async () => !!(job = await claim()));
        assert.equal(job.context.proposal_id, proposal.id);
        proposal = await api(
          prefix + `staging/${proposal.id}/`,
          "POST",
          {
            action: "save",
            expected_revision: proposal.revision,
            commands: [
              {
                type: "experiment",
                title: "New staged comparison",
                question: "Check this result?",
              },
            ],
          },
          200,
          job.token,
        );
        await page
          .getByRole("heading", { name: "New staged comparison", exact: true })
          .waitFor();
        await event("complete", { body: "Staging preview updated." });
      },
    );
    await check(
      "agent repairs the open staged LaTeX editor and renders its corrected buffer without committing",
      async () => {
        const dialog = page.getByRole("dialog", {
          name: "Staging workspace",
          exact: true,
        });
        const proposalId = new URL(page.url()).searchParams.get("staging");
        const proposalPath = prefix + `staging/${proposalId}/`;
        const proposalBefore = await api(proposalPath);
        const heads = await api(prefix + "branches/");
        await dialog
          .getByRole("button", { name: "Edit staged paper", exact: true })
          .click();
        const editor = dialog.locator(".staged-paper-editor");
        await editor
          .getByLabel("Source format", { exact: true })
          .selectOption("latex");
        await editor
          .getByRole("checkbox", { name: /Continuous.*preview/ })
          .uncheck();
        const source = editor.getByLabel("Paper source", { exact: true });
        const broken =
          "\\documentclass{article}\n\\begin{document}\n\\textbf{Staged correction\n\\end{document}\n";
        await source.fill(broken);
        await editor
          .getByRole("button", { name: "Compile preview", exact: true })
          .click();
        await editor
          .getByRole("alert")
          .filter({ hasText: "LaTeX compile failed" })
          .waitFor();
        await page
          .getByLabel("Message your agent")
          .fill(
            "Fix the missing brace in this staged paper; keep it in my editor.",
          );
        await page.getByLabel("Send message", { exact: true }).click();
        await until(async () => !!(job = await claim()));
        assert.ok(job.context.draft_id);
        const draftPath = prefix + `drafts/${job.context.draft_id}/`;
        const draft = await api(draftPath, "GET", undefined, 200, job.token);
        assert.equal(draft.payload.document.body, broken);
        const payload = structuredClone(draft.payload);
        const corrected = broken.replace(
          "{Staged correction\n",
          "{Staged correction}\n",
        );
        payload.document = {
          body: corrected,
          title: payload.document.title,
          format: "latex",
        };
        payload.compile_error = "";
        const rendered = page.waitForResponse(
          (response) =>
            response.url().endsWith("/edit/preview/") &&
            response.request().method() === "POST" &&
            response.request().postDataJSON().document.body === corrected,
        );
        await api(
          draftPath,
          "PATCH",
          { expected_revision: draft.revision, payload },
          200,
          job.token,
        );
        await until(async () => (await source.inputValue()) === corrected);
        assert.equal((await rendered).status(), 200);
        await until(async () => (await editor.locator("canvas").count()) > 0);
        assert.equal(await editor.locator(".banner.error").count(), 0);
        await page.screenshot({ path: resolve(output, "draft-review-agent-staged.png"), fullPage: true });
        assert.equal(
          (await api(proposalPath)).revision,
          proposalBefore.revision,
        );
        assert.deepEqual(await api(prefix + "branches/"), heads);
        await event("complete", {
          body: "Fixed source and preview; still uncommitted.",
        });
        await editor
          .getByRole("button", { name: "Save staged paper", exact: true })
          .click();
        await editor.waitFor({ state: "hidden" });
        await until(
          async () =>
            (await dialog.locator(".paper-comparison canvas").count()) >= 2,
        );
        assert.match(
          await dialog
            .locator("details[open] .staging-diff")
            .allTextContents()
            .then((parts) => parts.join("\n")),
          /Staged correction/,
        );
        assert.deepEqual(await api(prefix + "branches/"), heads);
        await page.goto(base);
        await page.getByLabel("Open private agent chat").click();
      },
    );
    await check(
      "new chat retains old history and privacy prevents another collaborator reading it",
      async () => {
        await page
          .getByRole("button", { name: "New chat", exact: true })
          .click();
        await until(
          async () => (await api(prefix + "chat/")).items.length === 2,
        );
        assert.ok(
          (await api(prefix + `chat/${chat.id}/messages/`)).items.some(
            (m) => m.body === "Comparison is ready for review.",
          ),
        );
        const other = await browser.newContext();
        const csrf = (
          await (await other.request.get(base + "/api/session/")).json()
        ).csrf;
        await other.request.post(base + "/api/login/", {
          headers: { "X-CSRFToken": csrf },
          data: { username: "alice", password: fixture.alice },
        });
        assert.equal(
          (
            await other.request.get(
              base + "/api/" + prefix + `chat/${chat.id}/`,
            )
          ).status(),
          404,
        );
        await other.close();
        await page.getByRole("button", { name: "Chats", exact: true }).click();
        await page.screenshot({
          path: resolve(output, "chat-light.png"),
          fullPage: true,
        });
        await page.evaluate(
          () => (document.documentElement.dataset.theme = "dark"),
        );
        await page.screenshot({
          path: resolve(output, "chat-dark.png"),
          fullPage: true,
        });
      },
    );
    assert.deepEqual(errors, []);
    console.log(`${count} chat browser checks passed`);
  } finally {
    clearInterval(heartbeat);
  }
} catch (error) {
  if (page)
    await page
      .screenshot({ path: resolve(output, "chat-failure.png"), fullPage: true })
      .catch(() => {});
  console.error(error);
  if (errors.length) console.error("Browser errors:", JSON.stringify(errors));
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  if (server) server.kill("SIGTERM");
  writeFileSync(resolve(output, "chat-browser.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
