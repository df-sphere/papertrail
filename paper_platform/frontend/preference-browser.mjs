import assert from "node:assert/strict";
import { resolve } from "node:path";

export async function preferenceBrowserChecks({
  page,
  api,
  pid,
  fixture,
  output,
  check,
}) {
  const before = await api(`papers/${pid}/branches/`);
  const auto = () => page.getByLabel("Always show comments", { exact: true });
  const chooseTab = async (name) =>
    page
      .getByRole("navigation")
      .getByRole("button", { name, exact: true })
      .click();
  async function openExperiments() {
    await page.getByLabel("Selected paper").selectOption(pid);
    await page.getByLabel("Workspace branch").selectOption("demo/charts");
    await chooseTab("Experiments");
    await page.locator(".experiment.card").first().waitFor();
  }
  const visibleDiscussions = () =>
    page.locator(".experiment.card .discussion-heading:visible");
  async function editor() {
    await chooseTab("Paper");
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
  await openExperiments();
  await check(
    "saved comment option opens every experiment and persists across reloads and papers without commits",
    async () => {
      assert.equal(await auto().isChecked(), false);
      assert.equal(await visibleDiscussions().count(), 0);
      await auto().check();
      assert.equal(
        await visibleDiscussions().count(),
        await page.locator(".experiment.card").count(),
      );
      await chooseTab("Paper");
      await page.locator("aside.discussion .discussion-heading").waitFor();
      await page.reload();
      await openExperiments();
      assert.equal(await auto().isChecked(), true);
      assert.equal(
        await visibleDiscussions().count(),
        await page.locator(".experiment.card").count(),
      );
      await page
        .getByLabel("Selected paper")
        .selectOption(fixture.paper_ids[1]);
      await auto().waitFor();
      assert.equal(await auto().isChecked(), true);
      await openExperiments();
      await page.screenshot({
        path: resolve(output, "preferences-desktop.png"),
        fullPage: true,
      });
      await auto().uncheck();
      assert.equal(await visibleDiscussions().count(), 0);
      await page
        .locator(".experiment.card")
        .first()
        .getByRole("button", { name: "Discuss", exact: true })
        .click();
      assert.equal(await visibleDiscussions().count(), 1);
      await page.reload();
      await openExperiments();
      assert.equal(await auto().isChecked(), false);
      assert.equal(await visibleDiscussions().count(), 0);
      assert.deepEqual(await api(`papers/${pid}/branches/`), before);
    },
  );
  await check(
    "continuous compilation persists through reopening and reload and still compiles after idle",
    async () => {
      let dialog = await editor();
      assert.equal(await continuous(dialog).isChecked(), false);
      await continuous(dialog).check();
      await closeEditor(dialog);
      dialog = await editor();
      assert.equal(await continuous(dialog).isChecked(), true);
      const preview = await page.waitForResponse(
        (response) =>
          response.url().endsWith("/edit/preview/") &&
          response.request().method() === "POST",
        { timeout: 60000 },
      );
      assert.equal(preview.status(), 200);
      await closeEditor(dialog);
      await page.reload();
      await page.getByLabel("Selected paper").selectOption(pid);
      dialog = await editor();
      assert.equal(await continuous(dialog).isChecked(), true);
      await continuous(dialog).uncheck();
      await closeEditor(dialog);
      await page.reload();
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
      assert.deepEqual(await api(`papers/${pid}/branches/`), before);
    },
  );
  await check(
    "saved preferences remain separate for users sharing the same browser",
    async () => {
      await auto().check();
      const dialog = await editor();
      await continuous(dialog).check();
      await closeEditor(dialog);
      async function login(username) {
        const origin = new URL(page.url()).origin;
        const token = async () =>
          (await (await page.request.get(origin + "/api/session/")).json())
            .csrf;
        let response = await page.request.post(origin + "/api/logout/", {
          headers: { "X-CSRFToken": await token() },
          data: {},
        });
        assert.equal(response.status(), 200);
        response = await page.request.post(origin + "/api/login/", {
          headers: { "X-CSRFToken": await token() },
          data: { username, password: fixture[username] },
        });
        assert.equal(response.status(), 200);
        await page.reload();
        await auto().waitFor();
      }
      await login("root");
      assert.equal(await auto().isChecked(), false);
      const rootEditor = await editor();
      assert.equal(await continuous(rootEditor).isChecked(), false);
      await closeEditor(rootEditor);
      await login("alice");
      assert.equal(await auto().isChecked(), true);
      const again = await editor();
      assert.equal(await continuous(again).isChecked(), true);
      await continuous(again).uncheck();
      await closeEditor(again);
      await openExperiments();
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "preferences-mobile.png"),
        fullPage: true,
      });
    },
  );
}
