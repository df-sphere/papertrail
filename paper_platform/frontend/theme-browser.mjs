import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";

export async function themeBrowserChecks({
  page,
  api,
  pid,
  fixture,
  output,
  check,
  sourceBranch = "demo/charts",
}) {
  const before = await api(`papers/${pid}/branches/`);
  const tab = (name) =>
    page
      .getByRole("navigation")
      .getByRole("button", { name, exact: true })
      .click();
  const original = () =>
    page.getByLabel("Original page colors", { exact: true }).last();
  async function paper() {
    await page.getByLabel("Selected paper").selectOption(pid);
    await page.getByLabel("Workspace branch").selectOption(sourceBranch);
    await tab("Paper");
  }
  async function preferences() {
    await page.getByRole("button", { name: /Account & agents/ }).click();
    const dialog = page.getByRole("dialog", {
      name: "Account & agents",
      exact: true,
    });
    await dialog
      .getByRole("heading", { name: "Preferences", exact: true })
      .waitFor();
    return dialog;
  }
  async function theme(value) {
    const dialog = await preferences();
    await dialog.getByLabel("Theme", { exact: true }).selectOption(value);
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await page.waitForFunction(
      (value) => document.documentElement.dataset.theme === value,
      value,
    );
  }
  async function pageColors(dark, selector = ".pdf-pages canvas") {
    await page.waitForFunction(
      ({ dark, selector }) => {
        const c = [...document.querySelectorAll(selector)].at(-1);
        if (!c || c.width < 300) return false;
        const pixel = c.getContext("2d").getImageData(5, 5, 1, 1).data;
        const expected = dark ? [48, 52, 56] : [255, 255, 255];
        return expected.every((v, i) => Math.abs(pixel[i] - v) <= 4);
      },
      { dark, selector },
    );
    if (dark) {
      const hasLightText = await page
        .locator(selector)
        .last()
        .evaluate((canvas) => {
          const pixels = canvas
            .getContext("2d")
            .getImageData(0, 0, canvas.width, canvas.height).data;
          let light = 0;
          for (let i = 0; i < pixels.length; i += 4) {
            if (pixels[i] > 215 && pixels[i + 1] > 215 && pixels[i + 2] > 215)
              light++;
          }
          return light > 100;
        });
      assert.ok(hasLightText, "The gray page must contain light rendered text");
    }
  }
  async function chartFingerprint() {
    await page.waitForFunction(() => {
      const c = document.querySelector(".chart-figure canvas");
      return c && c.width > 300;
    });
    await page
      .locator(".chart-figure")
      .first()
      .getByText("Rendering chart…", { exact: true })
      .waitFor({ state: "hidden" });
    return page
      .locator(".chart-figure canvas")
      .first()
      .evaluate((canvas) => {
        const bytes = canvas
          .getContext("2d")
          .getImageData(0, 0, canvas.width, canvas.height).data;
        let hash = 2166136261;
        for (const byte of bytes) hash = Math.imul(hash ^ byte, 16777619);
        return hash >>> 0;
      });
  }
  async function signOut() {
    const dialog = await preferences();
    await dialog.getByRole("button", { name: "Sign out", exact: true }).click();
    await page.getByLabel("Username", { exact: true }).waitFor();
  }
  async function signIn(username) {
    await page.getByLabel("Username", { exact: true }).fill(username);
    await page.getByLabel("Password", { exact: true }).fill(fixture[username]);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.getByLabel("Selected paper").waitFor();
  }
  await paper();
  await check(
    "dark preferences recolor the actual paper pixels and retain original figure colors",
    async () => {
      await pageColors(false);
      await theme("dark");
      await pageColors(true);
      await page.screenshot({
        path: resolve(output, "dark-paper-desktop.png"),
        fullPage: true,
      });
      await original().check();
      await pageColors(false);
      await page.reload();
      await paper();
      assert.equal(await original().isChecked(), true);
      await pageColors(false);
      await original().uncheck();
      await pageColors(true);
      await tab("Experiments");
      const darkFigure = await chartFingerprint();
      await theme("light");
      assert.equal(
        await chartFingerprint(),
        darkFigure,
        "Evidence figures must keep their exact colors",
      );
      await theme("dark");
      await page.screenshot({
        path: resolve(output, "dark-experiments-desktop.png"),
        fullPage: true,
      });
      assert.deepEqual(await api(`papers/${pid}/branches/`), before);
    },
  );
  await check(
    "theme survives refresh and the next login without transferring to another account",
    async () => {
      await page.reload();
      await paper();
      await pageColors(true);
      await signOut();
      await signIn("root");
      let dialog = await preferences();
      assert.equal(
        await dialog.getByLabel("Theme", { exact: true }).inputValue(),
        "light",
      );
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      assert.equal(
        await page.evaluate(() => document.documentElement.dataset.theme),
        "light",
      );
      // Hold a workspace refresh across logout: its stale load must not keep
      // the following login disabled or apply the previous account's state.
      await page.waitForFunction(
        () =>
          !document.querySelector('button[aria-label="Refresh workspace"]')
            ?.disabled,
      );
      let release, received;
      const gate = new Promise((resolve) => {
        release = resolve;
      });
      const held = new Promise((resolve) => {
        received = resolve;
      });
      const matches = (url) => url.pathname === `/api/papers/${pid}/`;
      await page.route(matches, async (route) => {
        const response = await route.fetch();
        received();
        await gate;
        await route.fulfill({ response });
      });
      try {
        await page
          .getByRole("button", { name: "Refresh workspace", exact: true })
          .click();
        await held;
        await signOut();
        assert.equal(
          await page
            .getByRole("button", { name: "Sign in", exact: true })
            .isEnabled(),
          true,
        );
      } finally {
        release();
        await page.unrouteAll({ behavior: "wait" });
      }
      await signIn("alice");
      await paper();
      await pageColors(true);
      dialog = await preferences();
      assert.equal(
        await dialog.getByLabel("Theme", { exact: true }).inputValue(),
        "dark",
      );
      await page.screenshot({
        path: resolve(output, "dark-preferences.png"),
        fullPage: true,
      });
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
    },
  );
  await check(
    "dark paper editor, compiled preview, diffs and mobile preferences remain readable",
    async () => {
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await editor
        .getByLabel("Continuous preview (after 3 seconds idle)", {
          exact: true,
        })
        .uncheck();
      await editor
        .getByRole("button", { name: "Compile preview", exact: true })
        .click();
      await editor.getByText("Matches this draft", { exact: true }).waitFor();
      await editor
        .locator('a[download="manuscript.pdf"][href^="blob:"]')
        .waitFor();
      await pageColors(true, ".editor-preview .pdf-pages canvas");
      await editor.screenshot({ path: resolve(output, "dark-editor.png") });
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await page.getByRole("button", { name: "Git diff", exact: true }).click();
      const diff = page.getByRole("dialog", {
        name: "Compare commits",
        exact: true,
      });
      await diff.screenshot({ path: resolve(output, "dark-diff.png") });
      await page.keyboard.press("Escape");
      await diff.waitFor({ state: "detached" });
      await page.setViewportSize({ width: 390, height: 844 });
      await paper();
      await pageColors(true);
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await page.screenshot({
        path: resolve(output, "dark-paper-mobile.png"),
        fullPage: true,
      });
      const dialog = await preferences();
      assert.ok(
        await dialog.evaluate((el) => el.scrollWidth <= innerWidth + 1),
      );
      await page.screenshot({
        path: resolve(output, "dark-preferences-mobile.png"),
        fullPage: true,
      });
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      await page.setViewportSize({ width: 1500, height: 1100 });
      await theme("light");
      await pageColors(false);
      await page.reload();
      await paper();
      assert.equal(
        await page.evaluate(() => document.documentElement.dataset.theme),
        "light",
      );
      assert.deepEqual(await api(`papers/${pid}/branches/`), before);
    },
  );
  writeFileSync(
    resolve(output, "theme-browser-summary.json"),
    JSON.stringify({ passed: 3, synthetic_only: true }, null, 2),
  );
}
