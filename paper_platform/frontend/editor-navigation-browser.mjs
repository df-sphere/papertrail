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
const runtime = mkdtempSync(resolve(tmpdir(), "paper-editor-navigation-"));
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
  await api("account/preferences/", "PATCH", { autoCompile: false });
  await page.goto(base);
  await page.locator("#paper-switch").selectOption(pid);
  await page.getByRole("button", { name: "Edit paper", exact: true }).click();
  const editor = page.getByRole("dialog", { name: "Edit paper", exact: true });
  const source = editor.getByLabel("Manuscript text", { exact: true });
  await source.waitFor();
  const switchLatex = editor.getByRole("button", {
    name: "Switch to LaTeX",
    exact: true,
  });
  if (await switchLatex.count()) await switchLatex.click();
  const manuscript =
    "\\documentclass{article}\n\\begin{document}\nFirst page target.\n\\newpage\n" +
    "% source context\n".repeat(65) +
    "Second page target.\n\\newpage\n" +
    "% more context\n".repeat(65) +
    "Third page target.\n\\end{document}\n";
  await source.fill(manuscript);
  async function position(text) {
    return source.evaluate((el, text) => {
      el.focus({ preventScroll: true });
      const offset = el.value.indexOf(text) + text.length;
      el.setSelectionRange(offset, offset);
      el.dispatchEvent(
        new KeyboardEvent("keyup", { key: "ArrowRight", bubbles: true }),
      );
      const overlay = el.closest(".paper-editor-overlay");
      const style = getComputedStyle(el);
      const line = el.value.slice(0, offset).split("\n").length - 1;
      const y =
        el.getBoundingClientRect().top +
        parseFloat(style.paddingTop) +
        line * parseFloat(style.lineHeight);
      overlay.scrollTop += y - 450;
      return overlay.scrollTop;
    }, text);
  }
  await check(
    "typing retains the source viewport in the middle and near the end",
    async () => {
      for (const text of ["Second page target.", "Third page target."]) {
        const before = await position(text);
        await page.keyboard.type(" Added words", { delay: 35 });
        await page.waitForTimeout(250);
        const after = await editor.evaluate((el) => el.scrollTop);
        console.log(JSON.stringify({ text, before, after }));
        assert.ok(
          Math.abs(after - before) < 4,
          "typing must not move the viewport: " + (after - before),
        );
      }
    },
  );
  const headsBefore = await api(prefix + "branches/");
  const pdf = editor.locator(".editor-preview .pdf");
  async function currentPage(number) {
    await pdf
      .getByLabel("Current PDF page", { exact: true })
      .filter({ hasText: `${number} / 3` })
      .waitFor();
  }
  async function compile() {
    await editor
      .getByRole("button", { name: "Compile preview", exact: true })
      .click();
    await editor.getByText("Matches this draft", { exact: true }).waitFor();
  }
  await check(
    "continuous PDF scrolling, arrow navigation and reverse source lookup coexist",
    async () => {
      await source.fill(manuscript);
      await position("Third page target.");
      await compile();
      await currentPage(3);
      assert.equal(await pdf.locator("[data-pdf-page]").count(), 3);
      const scrollBefore = await editor.evaluate((el) => el.scrollTop);
      await pdf.locator(".pdf-pages").evaluate((el) => {
        const target = el.querySelector('[data-pdf-page="2"]');
        el.scrollTop +=
          target.getBoundingClientRect().top -
          el.getBoundingClientRect().top -
          25;
      });
      await currentPage(2);
      assert.equal(await editor.evaluate((el) => el.scrollTop), scrollBefore);
      await pdf
        .getByRole("button", { name: "Previous page", exact: true })
        .click();
      await currentPage(1);
      await pdf.locator(".pdf-pages").hover();
      await page.mouse.wheel(0, 820);
      await currentPage(2);
      assert.equal(await editor.evaluate((el) => el.scrollTop), scrollBefore);
      await pdf.getByRole("button", { name: "Next page", exact: true }).click();
      await currentPage(3);
      await pdf
        .getByRole("button", { name: "Previous page", exact: true })
        .click();
      await currentPage(2);
      await page.waitForTimeout(200);
      const pdfScroll = await pdf
        .locator(".pdf-pages")
        .evaluate((el) => el.scrollTop);
      await editor
        .getByRole("button", { name: "Find page in source", exact: true })
        .click();
      assert.equal(
        await source.evaluate((el) =>
          el.value.slice(el.selectionStart, el.selectionEnd),
        ),
        "Second page target.",
      );
      await page.waitForTimeout(200);
      const afterReverse = await pdf
        .locator(".pdf-pages")
        .evaluate((el) => el.scrollTop);
      assert.ok(
        Math.abs(afterReverse - pdfScroll) < 3,
        JSON.stringify({ pdfScroll, afterReverse }),
      );
      const before = await editor.evaluate((el) => el.scrollTop);
      await page.keyboard.press("ArrowRight");
      await page.keyboard.type(" Updated", { delay: 35 });
      assert.ok(
        Math.abs((await editor.evaluate((el) => el.scrollTop)) - before) < 4,
      );
      assert.ok(
        await editor
          .getByRole("button", { name: "Find page in source", exact: true })
          .isDisabled(),
      );
      await compile();
      await currentPage(2);
      await editor
        .getByRole("checkbox", { name: /Continuous preview/ })
        .check();
      await position("Third page target.");
      await page.keyboard.type(" Auto update", { delay: 25 });
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      await currentPage(3);
      await editor
        .getByRole("checkbox", { name: /Continuous preview/ })
        .uncheck();
    },
  );
  await check(
    "PDF search highlights every match and navigates across pages and zoom levels",
    async () => {
      await pdf
        .getByLabel("Search manuscript", { exact: true })
        .fill("page target");
      await pdf.getByRole("button", { name: "Find", exact: true }).click();
      await pdf.getByText("Match 1 of 3 · page 1", { exact: true }).waitFor();
      await pdf
        .locator('[data-pdf-page="1"] .pdf-search-highlight.current')
        .first()
        .waitFor();
      await pdf
        .getByRole("button", { name: "Next PDF match", exact: true })
        .click();
      await pdf.getByText("Match 2 of 3 · page 2", { exact: true }).waitFor();
      await pdf
        .locator('[data-pdf-page="2"] .pdf-search-highlight.current')
        .first()
        .waitFor();
      await pdf
        .getByRole("button", { name: "Next PDF match", exact: true })
        .click();
      await pdf.getByText("Match 3 of 3 · page 3", { exact: true }).waitFor();
      await pdf.getByLabel("PDF zoom", { exact: true }).fill("125");
      await pdf.getByLabel("PDF zoom", { exact: true }).press("Enter");
      await page.waitForTimeout(250);
      const box = await pdf
        .locator('[data-pdf-page="3"] .pdf-search-highlight.current')
        .first()
        .boundingBox();
      assert.ok(box.width > 20 && box.height > 4, JSON.stringify(box));
      await pdf
        .getByRole("button", { name: "Next PDF match", exact: true })
        .click();
      await pdf.getByText("Match 1 of 3 · page 1", { exact: true }).waitFor();
      await pdf
        .getByRole("button", { name: "Previous PDF match", exact: true })
        .click();
      await pdf.getByText("Match 3 of 3 · page 3", { exact: true }).waitFor();
      // Lazy page remounts must not jump back to an old search result.
      await page.waitForTimeout(150);
      await pdf
        .getByRole("button", { name: "Previous page", exact: true })
        .click();
      await currentPage(2);
      await pdf
        .getByRole("button", { name: "Previous page", exact: true })
        .click();
      await currentPage(1);
      await page.waitForTimeout(200);
      await pdf.getByRole("button", { name: "Next page", exact: true }).click();
      await currentPage(2);
      await page.waitForTimeout(250);
      await currentPage(2);
      await pdf
        .getByLabel("Search manuscript", { exact: true })
        .fill("missing specific phrase");
      assert.equal(await pdf.locator(".pdf-search-highlight").count(), 0);
      await pdf.getByRole("button", { name: "Find", exact: true }).click();
      await pdf.getByText(/No matching text/).waitFor();
      await pdf.getByLabel("PDF zoom", { exact: true }).fill("100");
      await pdf.getByLabel("PDF zoom", { exact: true }).press("Enter");
    },
  );
  await check(
    "source Find highlights matches, selects exact text and supports keyboard access",
    async () => {
      const find = editor.getByRole("textbox", {
        name: "Find in source",
        exact: true,
      });
      await find.fill("page target");
      assert.equal(await editor.locator(".source-mirror mark").count(), 3);
      await editor
        .getByRole("button", { name: "Next source match", exact: true })
        .click();
      assert.equal(
        await source.evaluate((el) =>
          el.value.slice(el.selectionStart, el.selectionEnd),
        ),
        "page target",
      );
      assert.equal(
        await source.evaluate(
          (el) => el.value.slice(0, el.selectionStart).split("\n").length,
        ),
        70,
      );
      await currentPage(2);
      const rect = await editor
        .locator(".source-mirror mark.current")
        .boundingBox();
      assert.ok(
        rect.y > 100 && rect.y + rect.height < 1100,
        JSON.stringify(rect),
      );
      await page.keyboard.press("Control+f");
      assert.ok(await find.evaluate((el) => document.activeElement === el));
      await find.fill("\\newpage");
      assert.equal(await editor.locator(".source-mirror mark").count(), 2);
      await editor
        .getByRole("button", { name: "Find in source", exact: true })
        .click();
      assert.equal(
        await source.evaluate((el) =>
          el.value.slice(el.selectionStart, el.selectionEnd),
        ),
        "\\newpage",
      );
      await editor.getByRole("button", { name: "Clear", exact: true }).click();
      assert.equal(await editor.locator(".source-mirror mark").count(), 0);
    },
  );
  await check(
    "search and scrolling remain readable in dark mode and on a narrow screen",
    async () => {
      await page.evaluate(
        () => (document.documentElement.dataset.theme = "dark"),
      );
      await editor
        .getByRole("textbox", { name: "Find in source", exact: true })
        .fill("page target");
      await pdf
        .getByLabel("Search manuscript", { exact: true })
        .fill("page target");
      await pdf.getByRole("button", { name: "Find", exact: true }).click();
      await pdf.getByText("Match 1 of 3 · page 1", { exact: true }).waitFor();
      await editor.screenshot({
        path: resolve(output, "editor-navigation-dark.png"),
      });
      await page.setViewportSize({ width: 390, height: 844 });
      await editor.locator(".editor-preview").scrollIntoViewIfNeeded();
      assert.ok(await editor.evaluate((el) => el.scrollWidth <= innerWidth));
      await pdf.getByRole("button", { name: "Next page", exact: true }).click();
      await currentPage(2);
      await editor
        .getByRole("button", { name: "Find page in source", exact: true })
        .click();
      assert.ok(
        (
          await source.evaluate((el) =>
            el.value.slice(el.selectionStart, el.selectionEnd),
          )
        ).startsWith("Second page target."),
      );
      await editor.screenshot({
        path: resolve(output, "editor-navigation-mobile.png"),
      });
      await page.setViewportSize({ width: 1440, height: 1100 });
    },
  );
  assert.deepEqual(await api(prefix + "branches/"), headsBefore);
  assert.deepEqual(errors, []);
  console.log(`${count} editor navigation browser checks passed`);
} catch (error) {
  if (page)
    await page
      .screenshot({
        path: resolve(output, "editor-navigation-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
  console.error(error);
  if (errors.length) console.error("Browser errors:", JSON.stringify(errors));
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  if (server) server.kill("SIGTERM");
  writeFileSync(resolve(output, "editor-navigation-browser.log"), log);
  rmSync(runtime, { recursive: true, force: true });
}
