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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-pdf-settings-"));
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
  if (
    process.env.PAPER_BROWSER_ONLY &&
    !label.includes(process.env.PAPER_BROWSER_ONLY)
  )
    return;
  if (
    process.env.PAPER_BROWSER_SKIP &&
    label.includes(process.env.PAPER_BROWSER_SKIP)
  )
    return;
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

  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  const before = (await api(prefix + "branches/")).map((b) => [b.name, b.head]);
  const paper = (await api("papers/")).find((p) => p.id === pid);
  assert.ok(Number.isInteger(paper.number) && paper.number > 0);
  const mainPdf = () => page.locator(".document .pdf");
  async function home() {
    await page.goto(base);
    await page.locator("#paper-switch").selectOption(pid);
    await mainPdf().getByLabel("PDF zoom", { exact: true }).waitFor();
    await mainPdf().locator("canvas").first().waitFor({ state: "visible" });
  }
  async function setZoom(scope, value) {
    const input = scope.getByLabel("PDF zoom", { exact: true });
    await input.fill(String(value));
    await input.press("Enter");
    await until(
      async () => (await api("account/preferences/")).pdfZoom === value,
      "zoom stored",
    );
    await until(async () => !(await input.isDisabled()), "zoom controls ready");
  }
  await home();
  await check(
    "editable zoom and plus/minus save a shared percentage and resize the PDF",
    async () => {
      assert.equal(
        await mainPdf().getByLabel("PDF zoom", { exact: true }).inputValue(),
        "100",
      );
      const width = (await mainPdf().locator("canvas").first().boundingBox())
        .width;
      await setZoom(mainPdf(), 137);
      await until(
        async () =>
          (await mainPdf().locator("canvas").first().boundingBox()).width >
          width * 1.3,
      );
      await mainPdf()
        .getByRole("button", { name: "Zoom in", exact: true })
        .click();
      await until(
        async () => (await api("account/preferences/")).pdfZoom === 147,
      );
      await mainPdf()
        .getByRole("button", { name: "Zoom out", exact: true })
        .click();
      await until(
        async () => (await api("account/preferences/")).pdfZoom === 137,
      );
    },
  );
  await check(
    "invalid zoom is rejected and failed saves restore the previous setting visibly",
    async () => {
      const input = mainPdf().getByLabel("PDF zoom", { exact: true });
      for (const bad of ["", "0", "301", "125.5"]) {
        await input.fill(bad);
        await input.press("Enter");
        await mainPdf()
          .getByRole("alert")
          .filter({ hasText: "whole-number percentage" })
          .waitFor();
        assert.equal((await api("account/preferences/")).pdfZoom, 137);
        await input.press("Escape");
        assert.equal(await input.inputValue(), "137");
      }
      await page.route("**/api/account/preferences/", (route) =>
        route.request().method() === "PATCH"
          ? route.fulfill({
              status: 400,
              contentType: "application/json",
              body: JSON.stringify({ detail: "Injected save failure" }),
            })
          : route.continue(),
      );
      await input.fill("160");
      await input.press("Enter");
      await mainPdf()
        .getByRole("alert")
        .filter({ hasText: "Could not save your preference" })
        .waitFor();
      assert.equal(await input.inputValue(), "137");
      assert.equal((await api("account/preferences/")).pdfZoom, 137);
      await page.unroute("**/api/account/preferences/");
    },
  );
  await check(
    "account zoom survives reload and is private to each login; root alone sees Git import",
    async () => {
      await page
        .getByRole("button", {
          name: "Account & agents · Preferences",
          exact: true,
        })
        .click();
      const settings = page.getByRole("dialog", {
        name: "Account & agents",
        exact: true,
      });
      const input = settings.getByLabel("PDF zoom preference", { exact: true });
      assert.equal(await input.inputValue(), "137");
      await input.fill("125");
      await input.press("Enter");
      await until(
        async () => (await api("account/preferences/")).pdfZoom === 125,
      );
      await settings
        .getByRole("button", { name: "Close", exact: true })
        .click();
      assert.equal(
        await mainPdf().getByLabel("PDF zoom", { exact: true }).inputValue(),
        "125",
      );
      await home();
      assert.equal(
        await mainPdf().getByLabel("PDF zoom", { exact: true }).inputValue(),
        "125",
      );
      await page
        .getByRole("button", { name: "Add paper", exact: true })
        .click();
      const add = page.getByRole("dialog", { name: "Add paper", exact: true });
      await add
        .getByRole("button", { name: "Generate repository key", exact: true })
        .waitFor();
      await add.getByRole("button", { name: "Close", exact: true }).click();
      for (const username of ["root", "alice"]) {
        const peer = await browser.newContext();
        const csrf = (
          await (await peer.request.get(base + "/api/session/")).json()
        ).csrf;
        assert.equal(
          (
            await peer.request.post(base + "/api/login/", {
              headers: { "X-CSRFToken": csrf },
              data: { username, password: fixture[username] },
            })
          ).status(),
          200,
        );
        const ui = await peer.newPage();
        await ui.goto(base);
        await ui.locator("#paper-switch").selectOption(pid);
        const input = ui
          .locator(".document")
          .getByLabel("PDF zoom", { exact: true });
        await input.waitFor();
        assert.equal(
          await input.inputValue(),
          username === "root" ? "125" : "100",
        );
        assert.equal(
          await ui
            .getByRole("button", { name: "Add paper", exact: true })
            .count(),
          username === "root" ? 1 : 0,
        );
        await peer.close();
      }
    },
  );
  await check(
    "paper number and readable filename appear on page and actual PDF download",
    async () => {
      await page
        .getByRole("heading", { name: `Paper #${paper.number}`, exact: true })
        .waitFor();
      await page
        .locator(".document .section-heading")
        .getByText(paper.download_name, { exact: true })
        .waitFor();
      const downloadPromise = page.waitForEvent("download");
      await mainPdf()
        .getByRole("link", { name: "Download manuscript", exact: true })
        .click();
      const download = await downloadPromise;
      assert.equal(download.suggestedFilename(), paper.download_name);
      assert.equal(await download.failure(), null);
      assert.match(
        await page.locator(".private-badge").getAttribute("title"),
        /does not indicate Git/,
      );
    },
  );
  await check(
    "editor preview shares saved zoom across compilation and closing",
    async () => {
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      const switchLatex = editor.getByRole("button", {
        name: "Switch to LaTeX",
        exact: true,
      });
      if (await switchLatex.count()) await switchLatex.click();
      await editor
        .getByLabel("Manuscript text", { exact: true })
        .fill(
          "\\documentclass{article}\n\\begin{document}\nZoom persistence preview.\n\\end{document}\n",
        );
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      const pdf = editor.locator(".editor-preview .pdf");
      await pdf.locator("canvas").first().waitFor({ state: "visible" });
      assert.equal(
        await pdf.getByLabel("PDF zoom", { exact: true }).inputValue(),
        "125",
      );
      await setZoom(pdf, 150);
      const downloadPromise = page.waitForEvent("download");
      await pdf
        .getByRole("link", { name: "Download manuscript", exact: true })
        .click();
      assert.equal(
        (await downloadPromise).suggestedFilename(),
        paper.download_name,
      );
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await page
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      await editor.waitFor({ state: "hidden" });
      await mainPdf().getByLabel("PDF zoom", { exact: true }).waitFor();
      assert.equal(
        await mainPdf().getByLabel("PDF zoom", { exact: true }).inputValue(),
        "150",
      );
    },
  );
  await check(
    "Git diff previews share editable zoom between both PDFs",
    async () => {
      await page.getByRole("button", { name: "Git diff", exact: true }).click();
      const diff = page.getByRole("dialog", {
        name: "Compare commits",
        exact: true,
      });
      await diff
        .getByRole("button", { name: "Preview PDFs", exact: true })
        .click();
      const previews = diff.getByRole("region", {
        name: "Compared PDFs",
        exact: true,
      });
      await until(async () => (await previews.locator(".pdf").count()) === 2);
      for (const input of await previews
        .getByLabel("PDF zoom", { exact: true })
        .all())
        assert.equal(await input.inputValue(), "150");
      await setZoom(previews.locator(".pdf").first(), 175);
      assert.equal(
        await previews
          .locator(".pdf")
          .last()
          .getByLabel("PDF zoom", { exact: true })
          .inputValue(),
        "175",
      );
      assert.match(
        await diff
          .getByRole("link", { name: "Open From PDF", exact: true })
          .getAttribute("href"),
        /#zoom=175$/,
      );
      for (const viewer of await previews.locator(".pdf").all())
        await viewer.locator("canvas").first().waitFor({ state: "visible" });
      await diff.screenshot({ path: resolve(output, "pdf-zoom-diff.png") });
      await diff
        .getByRole("button", { name: "Close comparison", exact: true })
        .click();
    },
  );
  await check(
    "draft before/after PDFs and narrow dark view retain the same account zoom",
    async () => {
      const head = await api(prefix);
      let draft = await api(
        prefix + "staging/",
        "POST",
        {
          title: "Zoom preview draft",
          branch: "master",
          expected_head: head.id,
          review_first: true,
        },
        201,
      );
      draft = await api(prefix + "staging/" + draft.id + "/", "POST", {
        action: "save",
        expected_revision: draft.revision,
        commands: [
          {
            type: "paper",
            document: {
              format: "latex",
              title: head.state.title,
              body: "\\documentclass{article}\n\\begin{document}\nDraft zoom example.\n\\end{document}\n",
            },
          },
        ],
      });
      await page.goto(`${base}/?paper=${pid}&staging=${draft.id}`);
      const dialog = page.getByRole("dialog", {
        name: "Staging workspace",
        exact: true,
      });
      const compare = dialog.getByRole("region", {
        name: "Paper comparison",
        exact: true,
      });
      await until(async () => {
        const error = compare.getByRole("alert");
        if (await error.count()) throw Error(await error.innerText());
        return (await compare.locator('.pdf a[href^="blob:"]').count()) === 1;
      }, "draft compiled");
      assert.equal(await compare.locator(".pdf").count(), 2);
      for (const input of await compare
        .getByLabel("PDF zoom", { exact: true })
        .all())
        assert.equal(await input.inputValue(), "175");
      await setZoom(compare.locator(".pdf").last(), 115);
      assert.equal(
        await compare
          .locator(".pdf")
          .first()
          .getByLabel("PDF zoom", { exact: true })
          .inputValue(),
        "115",
      );
      await api("account/preferences/", "PATCH", { darkMode: true });
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await until(() =>
        page.evaluate(() => document.documentElement.dataset.theme === "dark"),
      );
      await page.setViewportSize({ width: 390, height: 844 });
      await compare.locator(".pdf-tools").last().scrollIntoViewIfNeeded();
      await compare
        .locator(".pdf")
        .last()
        .locator("canvas")
        .first()
        .waitFor({ state: "visible" });
      assert.ok(await compare.evaluate((el) => el.scrollWidth <= innerWidth));
      await page.screenshot({
        path: resolve(output, "pdf-zoom-draft-mobile.png"),
      });
    },
  );
  assert.deepEqual(
    (await api(prefix + "branches/")).map((b) => [b.name, b.head]),
    before,
  );
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "pdf-settings-summary.json"),
    JSON.stringify(
      {
        passed: count,
        errors,
        content_heads_preserved: true,
        synthetic_only: true,
      },
      null,
      2,
    ),
  );
} catch (error) {
  if (page)
    await page
      .screenshot({
        path: resolve(output, "pdf-settings-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
  console.error(error);
  if (errors.length) console.error("Browser errors:", JSON.stringify(errors));
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  if (server) server.kill("SIGTERM");
  writeFileSync(resolve(output, "pdf-settings-browser.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
