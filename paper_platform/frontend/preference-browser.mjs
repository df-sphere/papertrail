import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";

export async function preferenceBrowserChecks({
  page,
  api,
  pid,
  fixture,
  output,
  check,
  sourceBranch = "demo/charts",
}) {
  const before = await api(`papers/${pid}/branches/`);
  const origin = new URL(page.url()).origin;
  const endpoint = origin + "/api/account/preferences/";
  const legacyKey = "papertrail:preferences:v1:alice";
  const defaults = {
    darkMode: false,
    originalPaperColors: false,
    autoCompile: false,
    showPaperComments: true,
    showExperimentComments: false,
    showResolvedPaperComments: false,
    showResolvedExperimentComments: false,
  };
  const tab = (name) =>
    page
      .getByRole("navigation")
      .getByRole("button", { name, exact: true })
      .click();
  async function accountRequest(p, method = "GET", data) {
    const csrf = (await (await p.request.get(origin + "/api/session/")).json())
      .csrf;
    const response = await p.request.fetch(endpoint, {
      method,
      data,
      headers: { "X-CSRFToken": csrf },
    });
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  }
  async function workspace(p = page) {
    await p.getByLabel("Selected paper").selectOption(pid);
    await p.getByLabel("Workspace branch").selectOption(sourceBranch);
    await p.getByRole("button", { name: "Edit paper", exact: true }).waitFor();
  }
  async function menu(p = page) {
    await p.getByRole("button", { name: /Account & agents/ }).click();
    const dialog = p.getByRole("dialog", {
      name: "Account & agents",
      exact: true,
    });
    await dialog
      .getByRole("heading", { name: "Preferences", exact: true })
      .waitFor();
    return dialog;
  }
  const close = (dialog) =>
    dialog.getByRole("button", { name: "Close", exact: true }).click();
  async function change(dialog, label, value, p = page) {
    const field = dialog.getByLabel(label, { exact: true });
    const old =
      label === "Theme" ? await field.inputValue() : await field.isChecked();
    if (old === value) return;
    const response = p.waitForResponse(
      (r) => r.url() === endpoint && r.request().method() === "PATCH",
    );
    if (label === "Theme") await field.selectOption(value);
    else await field.setChecked(value);
    assert.equal((await response).status(), 200);
    await p.waitForFunction(
      () => !document.querySelector(".appearance-preferences select")?.disabled,
    );
  }
  const pageComments = () =>
    page.getByRole("checkbox", { name: /^Show (paper|experiment) comments$/ });
  async function changePageComments(value) {
    if ((await pageComments().isChecked()) === value) return;
    const response = page.waitForResponse(
      (r) => r.url() === endpoint && r.request().method() === "PATCH",
    );
    await pageComments().setChecked(value);
    assert.equal((await response).status(), 200);
    await page.waitForFunction(
      () =>
        !document.querySelector(
          "main .page-comment-preference input[aria-label]",
        )?.disabled,
    );
  }
  const discussions = () =>
    page.locator(".experiment.card .discussion-heading:visible");
  async function experiments() {
    await tab("Experiments");
    await page.locator(".experiment.card").first().waitFor();
  }
  async function editor() {
    await tab("Paper");
    await page.getByRole("button", { name: "Edit paper", exact: true }).click();
    const dialog = page.getByRole("dialog", {
      name: "Edit paper",
      exact: true,
    });
    await dialog.getByLabel("Manuscript text", { exact: true }).waitFor();
    return dialog;
  }
  const continuous = (dialog) =>
    dialog.getByLabel("Continuous preview (after 3 seconds idle)", {
      exact: true,
    });
  async function closeEditor(dialog) {
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
    await dialog.waitFor({ state: "detached" });
  }
  async function login(p, username) {
    const csrf = (await (await p.request.get(origin + "/api/session/")).json())
      .csrf;
    const response = await p.request.post(origin + "/api/login/", {
      headers: { "X-CSRFToken": csrf },
      data: { username, password: fixture[username] },
    });
    assert.equal(response.status(), 200);
  }

  await workspace();
  await check(
    "legacy browser preferences import once without replacing database choices",
    async () => {
      await accountRequest(page, "PATCH", { darkMode: false });
      await page.evaluate((key) => {
        localStorage.setItem(
          key,
          JSON.stringify({ alwaysShowComments: true, darkMode: true }),
        );
        localStorage.setItem(
          "papertrail:preferences:v1:another-user",
          '{"autoCompile":true}',
        );
      }, legacyKey);
      await page.reload();
      await workspace();
      let saved = await accountRequest(page);
      assert.equal(saved.darkMode, false);
      assert.equal(saved.showExperimentComments, true);
      assert.equal(
        await page.evaluate((key) => localStorage.getItem(key), legacyKey),
        null,
      );
      assert.ok(
        await page.evaluate(() =>
          localStorage.getItem("papertrail:preferences:v1:another-user"),
        ),
      );
      await accountRequest(page, "PATCH", { showExperimentComments: false });
      await page.evaluate(
        (key) => localStorage.setItem(key, '{"alwaysShowComments":true}'),
        legacyKey,
      );
      await page.reload();
      await workspace();
      saved = await accountRequest(page);
      assert.equal(
        saved.showExperimentComments,
        false,
        "Another browser's old choice must not replace the database",
      );
    },
  );

  await check(
    "paper and experiment comments have independent saved menu settings and paper uses the freed space",
    async () => {
      let dialog = await menu();
      await change(dialog, "Show paper comments", true);
      await change(dialog, "Show experiment comments", false);
      await close(dialog);
      assert.equal(
        await page.getByLabel("Always show comments", { exact: true }).count(),
        0,
      );
      await page
        .getByRole("complementary", { name: "Paper discussion" })
        .waitFor();
      const narrow = (await page.locator("section.document").boundingBox())
        .width;
      dialog = await menu();
      await change(dialog, "Show paper comments", false);
      await change(dialog, "Show experiment comments", true);
      await change(dialog, "Show resolved paper comments", false);
      await change(dialog, "Show resolved experiment comments", false);
      await close(dialog);
      assert.equal(await page.locator("aside.discussion").count(), 0);
      assert.ok(
        (await page.locator("section.document").boundingBox()).width >
          narrow + 200,
      );
      await experiments();
      assert.equal(
        await discussions().count(),
        await page.locator(".experiment.card").count(),
      );
      dialog = await menu();
      await change(dialog, "Show experiment comments", false);
      await close(dialog);
      assert.equal(await discussions().count(), 0);
      await page
        .locator(".experiment.card")
        .first()
        .getByRole("button", { name: "Discuss", exact: true })
        .click();
      assert.equal(await discussions().count(), 1);
      await page.reload();
      await workspace();
      assert.equal(await page.locator("aside.discussion").count(), 0);
      await experiments();
      assert.equal(await discussions().count(), 0);
      dialog = await menu();
      await change(dialog, "Show paper comments", true);
      await close(dialog);
      assert.equal(await discussions().count(), 0);
      await tab("Paper");
      await page
        .getByRole("complementary", { name: "Paper discussion" })
        .waitFor();
      await page.screenshot({
        path: resolve(output, "preferences-paper.png"),
        fullPage: true,
      });
    },
  );

  await check(
    "page comment controls and Preferences share database choices in both directions on desktop and mobile",
    async () => {
      assert.equal(await pageComments().isChecked(), true);
      await changePageComments(false);
      assert.equal(await page.locator("aside.discussion").count(), 0);
      assert.equal((await accountRequest(page)).showPaperComments, false);
      let dialog = await menu();
      assert.equal(
        await dialog
          .getByLabel("Show paper comments", { exact: true })
          .isChecked(),
        false,
      );
      assert.equal(
        await dialog
          .getByLabel("Show experiment comments", { exact: true })
          .isChecked(),
        false,
      );
      await change(dialog, "Show paper comments", true);
      await close(dialog);
      assert.equal(await pageComments().isChecked(), true);
      await experiments();
      assert.equal(await pageComments().isChecked(), false);
      await changePageComments(true);
      assert.equal(
        await discussions().count(),
        await page.locator(".experiment.card").count(),
      );
      dialog = await menu();
      assert.equal(
        await dialog
          .getByLabel("Show experiment comments", { exact: true })
          .isChecked(),
        true,
      );
      assert.equal(
        await dialog
          .getByLabel("Show paper comments", { exact: true })
          .isChecked(),
        true,
      );
      await change(dialog, "Show experiment comments", false);
      await close(dialog);
      assert.equal(await pageComments().isChecked(), false);
      assert.equal(await discussions().count(), 0);
      await page.reload();
      await workspace();
      assert.equal(await pageComments().isChecked(), true);
      await page.getByLabel("Workspace branch").selectOption("master");
      await pageComments().waitFor();
      assert.ok(
        await pageComments().isEnabled(),
        "Personal settings must be available on protected branches",
      );
      await page.getByLabel("Workspace branch").selectOption(sourceBranch);
      await page.setViewportSize({ width: 390, height: 844 });
      await changePageComments(false);
      assert.equal(await page.locator("aside.discussion").count(), 0);
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "page-comments-paper-mobile.png"),
        fullPage: true,
      });
      await experiments();
      await changePageComments(true);
      assert.equal(
        await discussions().count(),
        await page.locator(".experiment.card").count(),
      );
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "page-comments-experiments-mobile.png"),
        fullPage: true,
      });
      await changePageComments(false);
      await page.setViewportSize({ width: 1500, height: 1100 });
      await tab("Paper");
      await changePageComments(true);
      assert.deepEqual(await api(`papers/${pid}/branches/`), before);
    },
  );

  await check(
    "saved choices follow the account into a fresh browser and remain isolated from other users",
    async () => {
      let dialog = await menu();
      await change(dialog, "Theme", "dark");
      await change(dialog, "Original paper colors", true);
      await change(dialog, "Continuous LaTeX preview", true);
      await change(dialog, "Show paper comments", false);
      await change(dialog, "Show experiment comments", true);
      await close(dialog);
      const browser = page.context().browser();
      const context = await browser.newContext({
        viewport: { width: 1500, height: 1100 },
      });
      const other = await context.newPage();
      try {
        await login(other, "alice");
        await other.goto(origin);
        await workspace(other);
        assert.equal(await other.evaluate(() => localStorage.length), 0);
        assert.deepEqual(await accountRequest(other), {
          darkMode: true,
          originalPaperColors: true,
          autoCompile: true,
          showPaperComments: false,
          showExperimentComments: true,
          showResolvedPaperComments: false,
          showResolvedExperimentComments: false,
        });
        const otherMenu = await menu(other);
        assert.equal(
          await otherMenu.getByLabel("Theme", { exact: true }).inputValue(),
          "dark",
        );
        assert.equal(
          await otherMenu
            .getByLabel("Show paper comments", { exact: true })
            .isChecked(),
          false,
        );
        assert.equal(
          await otherMenu
            .getByLabel("Show experiment comments", { exact: true })
            .isChecked(),
          true,
        );
        assert.equal(
          await otherMenu
            .getByLabel("Continuous LaTeX preview", { exact: true })
            .isChecked(),
          true,
        );
        assert.equal(
          await otherMenu
            .getByLabel("Original paper colors", { exact: true })
            .isChecked(),
          true,
        );
        await change(otherMenu, "Show paper comments", true, other);
        await page.evaluate(() => window.dispatchEvent(new Event("focus")));
        await page
          .getByRole("complementary", { name: "Paper discussion" })
          .waitFor();
        await close(otherMenu);
        // The other account's server profile must remain separate.
        await login(other, "root");
        assert.deepEqual(await accountRequest(other), defaults);
      } finally {
        await context.close();
      }
      await page.evaluate(() => localStorage.clear());
      await page.reload();
      await workspace();
      assert.equal(
        await page.evaluate(() => document.documentElement.dataset.theme),
        "dark",
      );
    },
  );

  await check(
    "continuous preview saves from both menu and editor and still compiles after idle",
    async () => {
      const preview = page.waitForResponse(
        (r) =>
          r.url().endsWith("/edit/preview/") && r.request().method() === "POST",
        { timeout: 60000 },
      );
      let dialog = await editor();
      assert.equal(await continuous(dialog).isChecked(), true);
      assert.equal((await preview).status(), 200);
      await dialog.getByText("Matches this draft", { exact: true }).waitFor();
      const response = page.waitForResponse(
        (r) => r.url() === endpoint && r.request().method() === "PATCH",
      );
      await continuous(dialog).uncheck();
      assert.equal((await response).status(), 200);
      assert.equal((await accountRequest(page)).autoCompile, false);
      await closeEditor(dialog);
      dialog = await menu();
      assert.equal(
        await dialog
          .getByLabel("Continuous LaTeX preview", { exact: true })
          .isChecked(),
        false,
      );
      await change(dialog, "Continuous LaTeX preview", true);
      await close(dialog);
      dialog = await editor();
      assert.equal(await continuous(dialog).isChecked(), true);
      const disable = page.waitForResponse(
        (r) => r.url() === endpoint && r.request().method() === "PATCH",
      );
      await continuous(dialog).uncheck();
      assert.equal((await disable).status(), 200);
      await closeEditor(dialog);
      dialog = await menu();
      assert.equal(
        await dialog
          .getByLabel("Continuous LaTeX preview", { exact: true })
          .isChecked(),
        false,
      );
      await close(dialog);
      await page.reload();
      await workspace();
      dialog = await editor();
      assert.equal(await continuous(dialog).isChecked(), false);
      let previews = 0;
      const count = (request) => {
        if (request.url().endsWith("/edit/preview/")) previews++;
      };
      page.on("request", count);
      await page.waitForTimeout(3500);
      page.off("request", count);
      assert.equal(previews, 0);
      await closeEditor(dialog);
    },
  );

  await check(
    "failed preference writes show an error and restore the last saved choice; retry persists",
    async () => {
      let dialog = await menu();
      await change(dialog, "Show paper comments", true);
      await page.route(endpoint, (route) =>
        route.request().method() === "PATCH"
          ? route.fulfill({
              status: 503,
              contentType: "application/json",
              body: '{"detail":"Temporary test outage"}',
            })
          : route.continue(),
      );
      try {
        await dialog
          .getByLabel("Show paper comments", { exact: true })
          .uncheck();
        await dialog
          .getByRole("alert")
          .filter({ hasText: "Could not save" })
          .waitFor();
        assert.equal(
          await dialog
            .getByLabel("Show paper comments", { exact: true })
            .isChecked(),
          true,
        );
        assert.equal((await accountRequest(page)).showPaperComments, true);
        await close(dialog);
        await pageComments().uncheck();
        await page
          .getByRole("alert")
          .filter({ hasText: "Could not save" })
          .waitFor();
        assert.equal(await pageComments().isChecked(), true);
        assert.equal((await accountRequest(page)).showPaperComments, true);
      } finally {
        await page.unroute(endpoint);
      }
      await changePageComments(false);
      await page.reload();
      await workspace();
      assert.equal(await page.locator("aside.discussion").count(), 0);
      await page.setViewportSize({ width: 390, height: 844 });
      dialog = await menu();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "preferences-mobile.png"),
        fullPage: true,
      });
      await close(dialog);
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );

  await check(
    "a delayed save cannot apply one user's preferences after logout and another login",
    async () => {
      const dialog = await menu();
      let release, arrived;
      const gate = new Promise((resolve) => {
        release = resolve;
      });
      const received = new Promise((resolve) => {
        arrived = resolve;
      });
      await page.route(endpoint, async (route) => {
        if (route.request().method() !== "PATCH") return route.continue();
        const response = await route.fetch();
        arrived();
        await gate;
        await route.fulfill({ response });
      });
      try {
        await dialog.getByLabel("Show paper comments", { exact: true }).check();
        await received;
        await dialog
          .getByRole("button", { name: "Sign out", exact: true })
          .click();
        await page
          .getByRole("button", { name: "Sign in", exact: true })
          .waitFor();
        await page.getByLabel("Username", { exact: true }).fill("root");
        await page.getByLabel("Password", { exact: true }).fill(fixture.root);
        await page
          .getByRole("button", { name: "Sign in", exact: true })
          .click();
        await workspace();
        release();
        await page.unrouteAll({ behavior: "wait" });
        const rootMenu = await menu();
        assert.equal(
          await rootMenu.getByLabel("Theme", { exact: true }).inputValue(),
          "light",
        );
        assert.equal(
          await rootMenu
            .getByLabel("Show experiment comments", { exact: true })
            .isChecked(),
          false,
        );
        assert.equal(
          await rootMenu
            .getByLabel("Continuous LaTeX preview", { exact: true })
            .isChecked(),
          false,
        );
        await close(rootMenu);
      } finally {
        release();
        await page.unrouteAll({ behavior: "wait" });
      }
      await login(page, "alice");
      await accountRequest(page, "PATCH", defaults);
      await page.reload();
      await workspace();
      assert.deepEqual(await api(`papers/${pid}/branches/`), before);
    },
  );
  writeFileSync(
    resolve(output, "preferences-browser-summary.json"),
    JSON.stringify({ passed: 7, synthetic_only: true }, null, 2),
  );
}
