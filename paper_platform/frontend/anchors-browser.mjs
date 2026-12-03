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

const app = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const runtime = mkdtempSync(resolve(tmpdir(), "paper-anchors-browser-"));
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
  for (const args of [
    ["migrate", "--noinput"],
    ["seed_demo"],
    ["seed_annotation_demo"],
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
    viewport: { width: 1440, height: 1050 },
  });
  async function api(path, method = "GET", body, status = 200, token = "") {
    const csrf = (
      await (await context.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await context.request.fetch(base + "/api/" + path, {
      method,
      headers: {
        "X-CSRFToken": csrf,
        "Idempotency-Key": crypto.randomUUID(),
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
      data: body,
    });
    const value = await response.json();
    assert.equal(response.status(), status, JSON.stringify(value));
    return value;
  }
  await api("login/", "POST", { username: "alice", password: fixture.alice });
  page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  const pid = fixture.paper_ids[0];
  await page.locator("#paper-switch").selectOption(pid);
  await until(
    async () => (await page.locator("#paper-switch").inputValue()) === pid,
  );
  const nav = (name) =>
    page
      .locator(".sidebar nav")
      .getByRole("button", { name: new RegExp("^" + name) });
  const self = (await api(`papers/${pid}/participants/`)).find(
    (p) => p.kind === "user" && p.username === "alice",
  );
  const admin = await browser.newContext();
  const session = await (
    await admin.request.get(base + "/api/session/")
  ).json();
  assert.equal(
    (
      await admin.request.post(base + "/api/login/", {
        headers: { "X-CSRFToken": session.csrf },
        data: { username: "root", password: fixture.root },
      })
    ).status(),
    200,
  );
  const pdfScript = `import sys,json,base64,io
from reportlab.pdfgen.canvas import Canvas
out=io.BytesIO();c=Canvas(out,pagesize=(612,792),invariant=1)
for lines in json.loads(sys.argv[1]):
 c.setFont('Helvetica',12)
 for i,line in enumerate(lines): c.drawString(60,700-i*24,line)
 c.showPage()
c.save();print(base64.b64encode(out.getvalue()).decode())`;
  async function publish(pages) {
    const record = await api(`papers/${pid}/`);
    const csrf = (
      await (await admin.request.get(base + "/api/session/")).json()
    ).csrf;
    const response = await admin.request.post(
      base + `/api/papers/${pid}/manuscript/`,
      {
        headers: {
          "X-CSRFToken": csrf,
          "Idempotency-Key": crypto.randomUUID(),
        },
        data: {
          branch: "master",
          expected_head: record.id,
          note: "Synthetic annotation fixture",
          name: "anchor-fixture.pdf",
          pdf_base64: execFileSync(
            python,
            ["-c", pdfScript, JSON.stringify(pages)],
            { encoding: "utf8", env },
          ).trim(),
        },
      },
    );
    assert.equal(response.status(), 200);
    return response.json();
  }
  const line = "The measured accuracy improves by 15% against baseline.";
  const originalPages = [
    ["Opening notes."],
    [line, "Measurements remain illustrative."],
    ["Closing notes."],
  ];
  const original = await publish(originalPages);
  await api("account/preferences/", "PATCH", {
    showPaperComments: true,
    showResolvedPaperComments: false,
  });
  await page.reload();
  await page
    .getByLabel("Workspace branch", { exact: true })
    .selectOption("master");
  async function selectQuote(quote) {
    const span = page
      .locator(".paper-text-layer span")
      .filter({ hasText: line })
      .first();
    await span.waitFor();
    await span.scrollIntoViewIfNeeded();
    const box = await span.evaluate((element, quote) => {
      const text = element.firstChild,
        start = text.textContent.indexOf(quote),
        r = document.createRange();
      if (start < 0) throw Error("Fixture text not found");
      r.setStart(text, start);
      r.setEnd(text, start + quote.length);
      const b = r.getBoundingClientRect();
      return { x: b.x, y: b.y, width: b.width, height: b.height };
    }, quote);
    await page.mouse.move(box.x + 0.1, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width - 0.1, box.y + box.height / 2, {
      steps: 8,
    });
    await page.mouse.up();
    await page
      .getByRole("button", {
        name: "Add comment on selected text",
        exact: true,
      })
      .click();
  }
  async function areaSelect() {
    await page
      .getByRole("button", { name: "Comment on area", exact: true })
      .click();
    const picker = page.getByRole("group", { name: "Comment area selection" });
    await picker.focus();
    await picker.press("ArrowDown");
    await picker.press("Shift+ArrowRight");
    await page
      .getByRole("button", {
        name: /^(Add comment on selected area|Use selected area)$/,
      })
      .click();
  }
  let textThread, areaThread;
  await check(
    "select a passage on page two, address it and preserve the paper commit",
    async () => {
      await page
        .getByRole("button", { name: "Next page", exact: true })
        .click();
      await selectQuote("improves by 15%");
      const form = page.getByRole("form", { name: "Comment on selection" });
      await form
        .getByLabel("Your comment", { exact: true })
        .fill("Please verify this exact baseline.");
      await form.getByLabel("Selected passage recipient").selectOption(self.id);
      await form
        .getByRole("button", { name: "Post anchored comment", exact: true })
        .click();
      await until(async () => {
        textThread = Object.values(
          (await api(`papers/${pid}/discussions/?branch=master`)).threads,
        ).find((t) => t.anchor?.kind === "text");
        return !!textThread;
      });
      assert.equal(textThread.anchor.page, 2);
      assert.equal(textThread.anchor.quote, "improves by 15%");
      assert.equal(textThread.anchor.commit_id, original.id);
      assert.equal((await api(`papers/${pid}/`)).id, original.id);
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .waitFor();
      await page
        .getByRole("button", { name: "Open paper comment 1", exact: true })
        .waitFor();
      await page.screenshot({
        path: resolve(output, "anchors-text.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "highlight rectangles and selectable text stay aligned when zoom changes",
    async () => {
      const initial = await page
        .locator(".paper-highlight")
        .first()
        .evaluate((el) => {
          const a = el.getBoundingClientRect(),
            b = el.closest(".pdf-page-surface").getBoundingClientRect();
          return {
            x: (a.x - b.x) / b.width,
            y: (a.y - b.y) / b.height,
            width: a.width / b.width,
            height: a.height / b.height,
          };
        });
      await page.getByLabel("PDF zoom", { exact: true }).fill("150");
      await page.getByLabel("PDF zoom", { exact: true }).press("Enter");
      await until(
        async () =>
          await page
            .locator(".pdf-page-surface")
            .evaluate((el) => el.getBoundingClientRect().width > 900),
      );
      const after = await page
        .locator(".paper-highlight")
        .first()
        .evaluate((el) => {
          const a = el.getBoundingClientRect(),
            b = el.closest(".pdf-page-surface").getBoundingClientRect();
          return {
            x: (a.x - b.x) / b.width,
            y: (a.y - b.y) / b.height,
            width: a.width / b.width,
            height: a.height / b.height,
          };
        });
      for (const key of Object.keys(initial))
        assert.ok(Math.abs(initial[key] - after[key]) < 0.002);
      await page.getByLabel("PDF zoom", { exact: true }).fill("100");
      await page.getByLabel("PDF zoom", { exact: true }).press("Enter");
    },
  );
  await check(
    "area comments support keyboard selection and independent conversations",
    async () => {
      await page
        .getByRole("checkbox", { name: "Show paper comments", exact: true })
        .uncheck();
      await areaSelect();
      const form = page.getByRole("form", { name: "Comment on selection" });
      await form
        .getByLabel("Your comment", { exact: true })
        .fill("Review this figure area.");
      await form
        .getByRole("button", { name: "Post anchored comment", exact: true })
        .click();
      await until(async () => {
        areaThread = Object.values(
          (await api(`papers/${pid}/discussions/?branch=master`)).threads,
        ).find((t) => t.anchor?.kind === "area");
        return !!areaThread;
      });
      assert.equal(areaThread.anchor.rects.length, 1);
      assert.equal(areaThread.anchor.quote, "");
      assert.equal((await api(`papers/${pid}/`)).id, original.id);
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .waitFor();
      const card = page.locator(`[data-thread-id="${areaThread.id}"]`);
      await card.locator(".selected-comment-label").waitFor();
      const note = card.locator(".anchor-note");
      assert.equal(await note.getByRole("button").count(), 1);
      assert.equal(
        await note.locator(".anchor-page").textContent(),
        `Page ${areaThread.anchor.page}`,
      );
      const compact = await note.evaluate((el) => {
        const parts = [
          ".comment-number",
          ".anchor-page",
          ".anchor-jump-label",
        ].map((selector) => el.querySelector(selector).getBoundingClientRect());
        const centers = parts.map((rect) => rect.y + rect.height / 2);
        return {
          height: el.getBoundingClientRect().height,
          spread: Math.max(...centers) - Math.min(...centers),
        };
      });
      assert.ok(compact.height <= 64, `Area controls used ${compact.height}px`);
      assert.ok(
        compact.spread <= 2,
        "Comment number, page and action must share one line",
      );
      await page
        .locator(`[data-thread-id="${textThread.id}"]`)
        .locator(".anchor-jump")
        .click();
      await page
        .locator(`[data-anchor-id="${textThread.id}"].selected`)
        .first()
        .waitFor();
      await note.locator(".anchor-jump-label").click();
      await page
        .locator(`[data-anchor-id="${areaThread.id}"].selected`)
        .first()
        .waitFor();
      await card.locator(".selected-comment-label").waitFor();
      await page.screenshot({
        path: resolve(output, "anchors-inline-area.png"),
        fullPage: true,
      });
      assert.equal(
        await card
          .getByRole("button", { name: "Reattach", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await card
          .getByRole("button", { name: "View original area", exact: true })
          .count(),
        0,
      );
      // Showing the sidebar used to clip the manuscript header on medium screens.
      await page.setViewportSize({ width: 1200, height: 950 });
      const edit = page.getByRole("button", {
        name: "Edit paper",
        exact: true,
      });
      await edit.scrollIntoViewIfNeeded();
      assert.ok(
        await edit.evaluate((el) => {
          const a = el.getBoundingClientRect(),
            b = el.closest(".document").getBoundingClientRect();
          return a.left >= b.left && a.right <= b.right && a.width > 50;
        }),
      );
      await page.setViewportSize({ width: 1440, height: 1050 });
      await page
        .getByRole("checkbox", { name: "Show paper comments", exact: true })
        .check();
    },
  );
  await check("Pending opens the original page and highlight", async () => {
    await nav("Pending").click();
    await page
      .locator(".action-item")
      .filter({ hasText: "Please verify this exact baseline." })
      .getByRole("button", { name: "Open discussion" })
      .click();
    await page.locator('canvas[aria-label="Manuscript page 2"]').waitFor();
    await page.locator(`[data-thread-id="${textThread.id}"]`).waitFor();
    await page
      .getByRole("button", { name: "Edit paper", exact: true })
      .waitFor();
    assert.equal(await page.getByLabel("Workspace revision").inputValue(), "");
    await page
      .locator(`[data-anchor-id="${textThread.id}"].selected`)
      .first()
      .waitFor();
  });
  const movedPages = [
    originalPages[0],
    ["An inserted page."],
    originalPages[1],
    originalPages[2],
  ];
  let moved;
  await check(
    "unique passage moves to a new page while area comments require review",
    async () => {
      moved = await publish(movedPages);
      await page.reload();
      await page
        .getByRole("button", { name: "Next page", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Next page", exact: true })
        .click();
      const card = page.locator(`[data-thread-id="${textThread.id}"]`);
      await card.getByText("Moved", { exact: true }).waitFor();
      assert.equal(await card.locator(".anchor-page").textContent(), "Page 3");
      assert.equal(
        await card.locator(".anchor-location-status").getAttribute("title"),
        "Passage found on page 3 in this revision",
      );
      assert.equal(
        await card
          .getByRole("button", { name: "Reattach", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await card
          .getByRole("button", { name: "View original passage", exact: true })
          .count(),
        0,
      );
      await card.locator(".anchor-jump").click();
      await page.locator('canvas[aria-label="Manuscript page 3"]').waitFor();
      await page
        .locator(`[data-anchor-id="${textThread.id}"]`)
        .first()
        .waitFor();
      await page
        .locator("summary")
        .filter({ hasText: /^Location needs review/ })
        .click();
      await page
        .locator(`[data-thread-id="${areaThread.id}"]`)
        .getByText("Location needs review", { exact: true })
        .waitFor();
      assert.equal(
        await page.locator(`[data-anchor-id="${areaThread.id}"]`).count(),
        0,
      );
      await page.screenshot({
        path: resolve(output, "anchors-relocated.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "reattachment records a new location without replacing the original or resolving",
    async () => {
      await page
        .locator(`[data-thread-id="${areaThread.id}"]`)
        .getByRole("button", { name: "Reattach", exact: true })
        .click();
      await areaSelect();
      await page
        .getByRole("button", { name: "Save new location", exact: true })
        .click();
      await until(async () => {
        const row = (await api(`papers/${pid}/discussions/?branch=master`))
          .threads[areaThread.id];
        return row.anchor_updates?.length === 1;
      });
      const row = (await api(`papers/${pid}/discussions/?branch=master`))
        .threads[areaThread.id];
      assert.deepEqual(row.anchor, areaThread.anchor);
      assert.equal(row.display_anchor.commit_id, moved.id);
      assert.equal(row.resolved, false);
      assert.equal((await api(`papers/${pid}/`)).id, moved.id);
      await until(
        async () =>
          (await page
            .locator(`[data-thread-id="${areaThread.id}"]`)
            .getByRole("button", { name: "Reattach", exact: true })
            .count()) === 0,
      );
    },
  );
  await check(
    "changed passage stays unresolved and original reference opens the old PDF",
    async () => {
      await publish([
        movedPages[0],
        movedPages[1],
        [line.replace("15%", "10%"), originalPages[1][1]],
        movedPages[3],
      ]);
      await page.reload();
      await page
        .locator("summary")
        .filter({ hasText: /^Location needs review/ })
        .click();
      const card = page.locator(`[data-thread-id="${textThread.id}"]`);
      await card.getByText("Location needs review", { exact: true }).waitFor();
      assert.equal(
        (await api(`papers/${pid}/discussions/?branch=master`)).threads[
          textThread.id
        ].resolved,
        false,
      );
      await card
        .getByRole("button", { name: "View original passage", exact: true })
        .click();
      await page.locator('canvas[aria-label="Manuscript page 2"]').waitFor();
      await page
        .locator(`[data-anchor-id="${textThread.id}"].selected`)
        .first()
        .waitFor();
      assert.equal(
        await page.getByLabel("Workspace revision").inputValue(),
        original.id,
      );
      await page
        .getByRole("button", { name: "Edit current paper", exact: true })
        .waitFor();
    },
  );
  await check(
    "resolved highlights follow the saved paper preference and marker opens collapsed thread",
    async () => {
      const card = page.locator(`[data-thread-id="${textThread.id}"]`);
      await card.getByRole("button", { name: "Resolve", exact: true }).click();
      await until(async () => (await card.count()) === 0);
      await page
        .getByRole("checkbox", { name: "Show resolved comments", exact: true })
        .check();
      await card
        .getByRole("button", {
          name: "Expand resolved discussion",
          exact: true,
        })
        .waitFor();
      await page
        .getByRole("button", { name: /^Open resolved paper comment/ })
        .click();
      await card
        .getByRole("button", {
          name: "Collapse resolved discussion",
          exact: true,
        })
        .waitFor();
      await page
        .getByRole("checkbox", { name: "Show resolved comments", exact: true })
        .uncheck();
      await until(
        async () =>
          (await page
            .locator(`[data-anchor-id="${textThread.id}"]`)
            .count()) === 0,
      );
    },
  );
  await check(
    "pointer area selection can be cancelled and hiding comments removes active markers",
    async () => {
      await page
        .getByRole("button", { name: "Comment on area", exact: true })
        .click();
      const picker = page.getByRole("group", {
        name: "Comment area selection",
      });
      await picker.scrollIntoViewIfNeeded();
      const box = await picker.boundingBox();
      await page.mouse.move(box.x + box.width * 0.1, box.y + box.height * 0.1);
      await page.mouse.down();
      await page.mouse.move(
        box.x + box.width * 0.35,
        box.y + box.height * 0.2,
        { steps: 5 },
      );
      await page.mouse.up();
      await page
        .getByRole("button", {
          name: "Add comment on selected area",
          exact: true,
        })
        .click();
      await page
        .getByRole("button", { name: "Cancel selection comment", exact: true })
        .click();
      await page
        .getByRole("checkbox", { name: "Show paper comments", exact: true })
        .uncheck();
      await until(
        async () => (await page.locator(".paper-highlight").count()) === 0,
      );
      assert.equal(
        await page
          .getByRole("complementary", { name: "Paper discussion" })
          .count(),
        0,
      );
    },
  );
  await check(
    "dark mode and a narrow layout retain selectable manuscript text",
    async () => {
      await api("account/preferences/", "PATCH", {
        darkMode: true,
        showPaperComments: true,
      });
      await page.reload();
      await page.setViewportSize({ width: 850, height: 950 });
      await until(
        async () => (await page.locator(".paper-text-layer span").count()) > 0,
      );
      assert.equal(
        await page.locator("html").getAttribute("data-theme"),
        "dark",
      );
      assert.ok(
        await page
          .locator(".pdf-page-surface")
          .evaluate((el) => el.getBoundingClientRect().width > 100),
      );
      await page.screenshot({
        path: resolve(output, "anchors-dark-narrow.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "three-page example uses matching numbers and clear selection in both directions",
    async () => {
      const papers = await api("papers/");
      const demo = papers.find(
        (p) => p.title === "Paper comments — three-page demo",
      );
      assert.ok(demo);
      await page.setViewportSize({ width: 1440, height: 1050 });
      await page.locator("#paper-switch").selectOption(demo.id);
      await page
        .getByRole("button", { name: "Open paper comment 1", exact: true })
        .click();
      const card1 = page
        .locator(".thread")
        .filter({ hasText: "Demo comment 1:" });
      await card1.locator(".selected-comment-label").waitFor();
      assert.equal(await card1.getAttribute("aria-current"), "true");
      const card4 = page
        .locator(".thread")
        .filter({ hasText: "Demo comment 4:" });
      assert.equal(await card4.count(), 0);
      await page
        .getByRole("button", { name: "Next page", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Next page", exact: true })
        .click();
      await card4
        .getByRole("button", { name: "Show comment 4 on paper", exact: true })
        .click();
      await page.locator('canvas[aria-label="Manuscript page 3"]').waitFor();
      await page
        .getByRole("button", { name: "Open paper comment 4", exact: true })
        .click();
      await card4.locator(".selected-comment-label").waitFor();
      assert.equal(await card1.count(), 0);
      await page
        .getByRole("button", { name: "Previous page", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Open paper comment 2", exact: true })
        .waitFor();
      await page
        .getByRole("button", { name: "Open paper comment 3", exact: true })
        .click();
      const card3 = page
        .locator(".thread")
        .filter({ hasText: "Demo comment 3:" });
      await card3.locator(".selected-comment-label").waitFor();
      // Marker navigation scrolls to the card, without a competing PDF scroll.
      await page.waitForTimeout(300);
      assert.ok(
        await card3.evaluate((el) => {
          const b = el.getBoundingClientRect();
          return b.top >= 0 && b.top < innerHeight;
        }),
      );
      await page
        .getByRole("button", { name: "Previous page", exact: true })
        .click();
      await card1
        .getByRole("button", { name: "Show comment 1 on paper", exact: true })
        .click();
      await page.locator('canvas[aria-label="Manuscript page 1"]').waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "Reattach", exact: true })
          .count(),
        0,
      );
      await page.screenshot({
        path: resolve(output, "anchors-multipage.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "hidden comments allow wheel scrolling and showing comments retains the current page",
    async () => {
      const show = page.getByRole("checkbox", {
        name: "Show paper comments",
        exact: true,
      });
      await show.uncheck();
      const reader = page.locator(".pdf-continuous");
      await reader.waitFor();
      assert.equal(await reader.locator("[data-pdf-page]").count(), 3);
      await reader.scrollIntoViewIfNeeded();
      await reader.hover();
      await page.mouse.wheel(0, 1300);
      await until(
        async () =>
          (await page.getByLabel("Current PDF page").textContent()).trim() ===
          "2 / 3",
      );
      await show.check();
      await page.locator('canvas[aria-label="Manuscript page 2"]').waitFor();
      assert.equal(await page.locator("[data-pdf-page]").count(), 1);
      assert.equal(
        await page.locator(".paper-page-discussion .thread").count(),
        2,
      );
      assert.equal(
        await page
          .locator(".thread")
          .filter({ hasText: "Demo comment 1:" })
          .count(),
        0,
      );
      assert.equal(
        await page
          .locator(".thread")
          .filter({ hasText: "Demo comment 4:" })
          .count(),
        0,
      );
      await page
        .getByRole("button", { name: "Comment on area", exact: true })
        .click();
      await page
        .getByRole("button", {
          name: "Add comment on selected area",
          exact: true,
        })
        .click();
      await page
        .getByRole("form", { name: "Comment on selection" })
        .getByText("Selected area · Page 2")
        .waitFor();
      await page
        .getByRole("button", { name: "Cancel selection comment", exact: true })
        .click();
      await show.uncheck();
      await until(
        async () =>
          (await page.getByLabel("Current PDF page").textContent()).trim() ===
          "2 / 3",
      );
      await page.getByLabel("Search manuscript").fill("A real conclusion");
      await page.getByRole("button", { name: "Find", exact: true }).click();
      await until(
        async () =>
          (await page.getByLabel("Current PDF page").textContent()).trim() ===
          "3 / 3",
      );
      await show.check();
      await page.locator('canvas[aria-label="Manuscript page 3"]').waitFor();
      assert.equal(
        await page.locator(".paper-page-discussion .thread").count(),
        1,
      );
      await page
        .getByRole("button", { name: "Open paper comment 4", exact: true })
        .waitFor();
      await page.screenshot({
        path: resolve(output, "anchors-page-comments.png"),
        fullPage: true,
      });
    },
  );
  await check(
    "general comments stay in a separate collapsed group",
    async () => {
      const id = await page.locator("#paper-switch").inputValue();
      const head = await api(`papers/${id}/`);
      await api(`papers/${id}/discussions/`, "POST", {
        branch: "master",
        commit_id: head.id,
        command: {
          type: "comment",
          body: "Synthetic general paper discussion.",
          target: { kind: "paper", id: "paper" },
        },
      });
      await page.reload();
      await page.locator("#paper-switch").selectOption(id);
      const group = page
        .locator("details.paper-discussion-group")
        .filter({ hasText: "General comments" });
      await group.waitFor();
      assert.equal(await group.getAttribute("open"), null);
      await group.locator("summary").click();
      await group
        .getByText("Synthetic general paper discussion.", { exact: true })
        .waitFor();
      assert.equal((await api(`papers/${id}/`)).id, head.id);
    },
  );
  await check(
    "Cancel closes an unchanged editor and explicitly discards changed drafts",
    async () => {
      await api("account/preferences/", "PATCH", { autoCompile: false });
      await page.reload();
      const id = await page.locator("#paper-switch").inputValue();
      const before = (await api(`papers/${id}/`)).id;
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      await editor.getByLabel("Manuscript text", { exact: true }).waitFor();
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor.waitFor({ state: "detached" });
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const text = editor.getByLabel("Manuscript text", { exact: true });
      await text.waitFor();
      await text.fill((await text.inputValue()) + "\nUnsaved test edit.");
      await editor.evaluate((el) => (el.scrollTop = el.scrollHeight));
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      const confirmation = page.getByRole("dialog", {
        name: "Discard this unsaved draft?",
        exact: true,
      });
      await confirmation.waitFor();
      assert.ok(
        await confirmation.evaluate((el) => {
          const b = el.getBoundingClientRect();
          return b.top >= 0 && b.bottom <= innerHeight;
        }),
      );
      await confirmation
        .getByRole("button", { name: "Keep editing", exact: true })
        .click();
      assert.ok((await text.inputValue()).endsWith("Unsaved test edit."));
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await confirmation
        .getByRole("button", { name: "Discard draft", exact: true })
        .click();
      await editor.waitFor({ state: "detached" });
      await page.locator(".document").waitFor();
      assert.equal((await api(`papers/${id}/`)).id, before);
    },
  );
  await check(
    "Cancel remains usable while the editor is still loading",
    async () => {
      const id = await page.locator("#paper-switch").inputValue();
      let release;
      const gate = new Promise((resolve) => (release = resolve));
      const held = [];
      const pattern = `**/api/papers/${id}/?branch=master`;
      await page.route(pattern, (route) => {
        const work = gate.then(() => route.continue());
        held.push(work);
        return work;
      });
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await until(async () => held.length > 0);
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await editor.waitFor({ state: "detached" });
      release();
      await Promise.all(held);
      await page.unroute(pattern);
      await page.locator(".document").waitFor();
    },
  );
  await admin.close();
  assert.deepEqual(errors, []);
  writeFileSync(
    resolve(output, "anchors-browser-summary.json"),
    JSON.stringify(
      { passed: count, console_errors: errors, synthetic_only: true },
      null,
      2,
    ),
  );
} catch (error) {
  writeFileSync(resolve(output, "anchors-server.log"), log);
  if (page && !page.isClosed())
    await page
      .screenshot({
        path: resolve(output, "anchors-failure.png"),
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
