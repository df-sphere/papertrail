import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { execFileSync } from "node:child_process";
import { tableBrowserChecks } from "./table-browser.mjs";

export async function evidenceBrowserChecks({
  page,
  api,
  rootApi,
  pid,
  output,
  check,
  app,
  runtime,
  python,
}) {
  const fixtures = resolve(runtime, "chart-fixtures");
  const script = resolve(app, "examples/charts/plot_demo.py");
  const input = resolve(app, "examples/charts/results.csv");
  execFileSync(python, [script, "--input", input, "--output-dir", fixtures]);
  const variantInput = resolve(fixtures, "results.csv");
  writeFileSync(
    variantInput,
    readFileSync(input, "utf8").replace("1.22", "1.12"),
  );
  const variants = resolve(fixtures, "updated");
  execFileSync(python, [
    script,
    "--input",
    variantInput,
    "--output-dir",
    variants,
  ]);
  const branch = "draft/chart-evidence";
  const master = await rootApi(`papers/${pid}/`);
  await api(`papers/${pid}/branches/`, "POST", {
    name: branch,
    from_branch: "master",
    base_commit: master.id,
    expected_head: master.id,
    note: "Exercise uploaded chart evidence",
  });
  async function head(name = branch) {
    return api(`papers/${pid}/?branch=${encodeURIComponent(name)}`);
  }
  async function refresh() {
    await page
      .getByRole("button", { name: "Refresh workspace", exact: true })
      .click();
    await page.waitForFunction(
      () =>
        !document.querySelector('button[aria-label="Refresh workspace"]')
          ?.disabled,
    );
  }
  await page.getByLabel("Selected paper").selectOption(pid);
  await refresh();
  await page.getByLabel("Workspace branch").selectOption(branch);
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Experiments", exact: true })
    .click();
  let first, updated, experimentId;
  const card = () => page.locator(`[data-experiment-id="${experimentId}"]`);
  async function save(dialog, note) {
    await dialog.getByLabel("Commit comment", { exact: true }).fill(note);
    const response = page.waitForResponse(
      (r) => r.url().endsWith("/experiments/") && r.status() === 200,
    );
    await dialog
      .getByRole("button", { name: "Save to workspace", exact: true })
      .click();
    const result = await (await response).json();
    await dialog.waitFor({ state: "detached" });
    return result;
  }
  async function fillRecipe(recipe, title, data) {
    await recipe.getByLabel("Set title", { exact: true }).fill(title);
    await recipe
      .getByLabel("Run command", { exact: true })
      .fill("python plot_demo.py --input results.csv --output-dir .");
    await recipe
      .getByLabel("Dependency versions", { exact: true })
      .fill("Python 3.13; reportlab 4.5.1");
    await recipe
      .getByLabel("Parameters and random seeds", { exact: true })
      .fill("No randomness. Synthetic CSV values.");
    await recipe
      .getByLabel("Producing scripts", { exact: true })
      .setInputFiles(script);
    await recipe
      .getByLabel("Input data files", { exact: true })
      .setInputFiles(data);
    await recipe
      .locator(".reproduction-file")
      .filter({ hasText: "results.csv" })
      .waitFor();
  }
  async function waitFigures(locator, count) {
    await locator.locator(".chart-figure canvas").first().waitFor();
    await page.waitForFunction(
      ({ id, count }) => {
        const canvases = document.querySelectorAll(
          `[data-experiment-id="${id}"] .chart-figure canvas`,
        );
        return (
          canvases.length === count &&
          Array.from(canvases).every((c) => c.width > 600)
        );
      },
      { id: experimentId, count },
    );
  }

  await check(
    "experiment subsections, two uploaded charts and a shared reproduction set save in one commit",
    async () => {
      const before = await head();
      await page
        .getByRole("button", { name: "Add experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Add experiment",
        exact: true,
      });
      await dialog
        .getByLabel("Title", { exact: true })
        .fill("Uploaded chart experiment");
      await dialog
        .getByLabel("Research question or narrative evidence")
        .fill("How does chart history behave?");
      await dialog
        .getByLabel("Summary", { exact: true })
        .fill("Initial synthetic summary");
      await dialog
        .getByLabel("Conclusions", { exact: true })
        .fill("No scientific claim");
      await dialog
        .getByRole("button", { name: "Add subsection", exact: true })
        .click();
      await dialog
        .getByLabel("Subsection title", { exact: true })
        .fill("Method");
      await dialog
        .getByLabel("Subsection explanation", { exact: true })
        .fill("A text-only description");
      await dialog
        .getByRole("button", { name: "Add subsection", exact: true })
        .click();
      await dialog
        .getByLabel("Subsection title", { exact: true })
        .fill("Results");
      await dialog
        .getByLabel("Subsection explanation", { exact: true })
        .fill("Original chart explanation");
      const subsection = dialog.locator(".subsection-editor").nth(1);
      for (const [index, name, file] of [
        [0, "Training loss", "loss.pdf"],
        [1, "Validation accuracy", "accuracy.pdf"],
      ]) {
        await subsection
          .getByRole("button", { name: "Add chart", exact: true })
          .click();
        const chart = subsection.locator(".chart-editor").nth(index);
        await chart.getByLabel("Chart title", { exact: true }).fill(name);
        await chart
          .getByLabel("Chart explanation", { exact: true })
          .fill("Synthetic caption: " + name);
        await chart
          .getByLabel("Figure file", { exact: true })
          .setInputFiles(resolve(fixtures, file));
        await chart
          .getByLabel("Replace figure file", { exact: true })
          .waitFor();
      }
      await fillRecipe(
        dialog.locator(".reproduction-editor"),
        "Shared synthetic recipe",
        input,
      );
      await dialog
        .getByRole("button", { name: "View diff", exact: true })
        .click();
      await dialog
        .getByLabel("Experiment diff")
        .getByText("Changes in this save")
        .waitFor();
      assert.ok(
        (await dialog.getByLabel("Experiment diff").textContent()).includes(
          "loss.pdf",
        ),
      );
      assert.equal(
        (await head()).id,
        before.id,
        "preview/diff must not commit",
      );
      first = await save(
        dialog,
        "Add subsection explanations and paired chart files",
      );
      assert.equal(first.sequence, before.sequence + 1);
      const ex = Object.values(first.state.experiments).find(
        (ex) => ex.title === "Uploaded chart experiment",
      );
      experimentId = ex.id;
      assert.equal(ex.evidence.subsections.length, 2);
      assert.equal(ex.evidence.subsections[1].charts.length, 2);
      assert.equal(Object.keys(ex.evidence.reproductions).length, 1);
      assert.equal(
        Object.keys(first.state.artifacts).length -
          Object.keys(before.state.artifacts).length,
        4,
      );
      await waitFigures(card(), 2);
      await card()
        .getByText("Original chart explanation", { exact: true })
        .waitFor();
      await card().locator(".reproduction-details summary").click();
      const download = card().locator('a[href*="name=plot_demo.py"]');
      const response = await page.request.get(
        new URL(await download.getAttribute("href"), page.url()).href,
      );
      assert.equal(response.status(), 200);
      assert.deepEqual(await response.body(), readFileSync(script));
      assert.match(response.headers()["content-disposition"], /attachment/);
      await card().screenshot({
        path: resolve(output, "experiment-charts-desktop.png"),
      });
    },
  );

  await check(
    "editing subsections replaces a chart and its inputs together and preserves order",
    async () => {
      await card()
        .getByRole("button", { name: "Edit experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Edit experiment",
        exact: true,
      });
      await dialog
        .getByLabel("Title", { exact: true })
        .fill("Updated chart experiment");
      await dialog
        .getByLabel("Summary", { exact: true })
        .fill("Updated synthetic summary");
      await dialog
        .getByLabel("Conclusions", { exact: true })
        .fill("Edited conclusions");
      const section = dialog.locator(".subsection-editor").nth(1);
      await section
        .getByRole("button", { name: "Edit subsection", exact: true })
        .click();
      await section
        .getByLabel("Subsection explanation", { exact: true })
        .fill("Updated chart explanation");
      const chart = section.locator(".chart-editor").first();
      await chart
        .getByLabel("Replace figure file", { exact: true })
        .setInputFiles(resolve(variants, "loss.pdf"));
      await dialog
        .getByRole("button", { name: "Add reproduction recipe", exact: true })
        .click();
      await fillRecipe(
        dialog.locator(".reproduction-editor").nth(1),
        "Updated synthetic recipe",
        variantInput,
      );
      await chart
        .getByLabel("Reproduction recipe", { exact: true })
        .selectOption({ label: "Updated synthetic recipe" });
      await chart
        .getByLabel("Chart explanation", { exact: true })
        .fill("A new figure with matching updated inputs");
      await chart
        .getByRole("button", { name: "Move chart down", exact: true })
        .click();
      await section
        .getByRole("button", { name: "Move subsection up", exact: true })
        .click();
      updated = await save(
        dialog,
        "Replace loss chart with matching input version",
      );
      const evidence = updated.state.experiments[experimentId].evidence;
      assert.equal(evidence.subsections[0].title, "Results");
      assert.equal(
        evidence.subsections[0].charts[0].title,
        "Validation accuracy",
      );
      assert.notEqual(
        evidence.subsections[0].charts[1].figure.sha256,
        first.state.experiments[experimentId].evidence.subsections[1].charts[0]
          .figure.sha256,
      );
      assert.equal(updated.parent, first.id);
      await waitFigures(card(), 2);
      await card()
        .getByText("Updated chart explanation", { exact: true })
        .waitFor();
    },
  );

  await check(
    "historical experiment revisions restore matching chart files, explanations and recipes",
    async () => {
      await page.getByLabel("Workspace revision").selectOption(first.id);
      await card()
        .getByRole("heading", {
          name: "Uploaded chart experiment",
          exact: true,
        })
        .waitFor();
      await card()
        .getByText("Original chart explanation", { exact: true })
        .waitFor();
      assert.equal(
        await card()
          .getByRole("button", { name: "Edit experiment", exact: true })
          .count(),
        0,
      );
      const originalFigure =
        first.state.experiments[experimentId].evidence.subsections[1].charts[0]
          .figure.sha256;
      assert.ok(
        (
          await card()
            .getByRole("link", { name: "Download figure", exact: true })
            .first()
            .getAttribute("href")
        ).includes(originalFigure),
      );
      await page
        .getByRole("button", { name: "Branch from this revision", exact: true })
        .click();
      await page.getByLabel("New branch name").fill("draft/restored-charts");
      await page
        .getByLabel("Branch purpose")
        .fill("Restore complete chart evidence");
      await page
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await page.waitForFunction(
        () =>
          document.querySelector('select[aria-label="Workspace branch"]')
            ?.value === "draft/restored-charts",
      );
      const restored = await head("draft/restored-charts");
      assert.deepEqual(restored.state, first.state);
      await card()
        .getByRole("button", { name: "Edit experiment", exact: true })
        .waitFor();
    },
  );

  await check(
    "removing a chart and subsection creates a new snapshot while older figures remain available",
    async () => {
      await card()
        .getByRole("button", { name: "Edit experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Edit experiment",
        exact: true,
      });
      await dialog
        .locator(".subsection-editor")
        .first()
        .getByRole("button", { name: "Remove subsection", exact: true })
        .click();
      const section = dialog.locator(".subsection-editor");
      await section
        .getByRole("button", { name: "Edit subsection", exact: true })
        .click();
      await section
        .locator(".chart-editor")
        .first()
        .getByRole("button", { name: "Remove chart", exact: true })
        .click();
      const saved = await save(
        dialog,
        "Remove one chart from the restored draft",
      );
      assert.equal(
        saved.state.experiments[experimentId].evidence.subsections.length,
        1,
      );
      assert.equal(
        saved.state.experiments[experimentId].evidence.subsections[0].charts
          .length,
        1,
      );
      await waitFigures(card(), 1);
      const originalFigure =
        first.state.experiments[experimentId].evidence.subsections[1].charts[0]
          .figure;
      const old = await page.request.get(
        new URL(
          `/api/papers/${pid}/artifacts/${originalFigure.sha256}/`,
          page.url(),
        ).href,
      );
      assert.equal(old.status(), 200);
      assert.deepEqual(
        await old.body(),
        readFileSync(resolve(fixtures, "loss.pdf")),
      );
    },
  );

  await check(
    "incomplete uploads and stale experiment saves keep the draft without a partial commit",
    async () => {
      await page.getByLabel("Workspace branch").selectOption(branch);
      await card()
        .getByRole("heading", { name: "Updated chart experiment", exact: true })
        .waitFor();
      await card()
        .getByRole("button", { name: "Edit experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Edit experiment",
        exact: true,
      });
      const section = dialog.locator(".subsection-editor").first();
      await section
        .getByRole("button", { name: "Edit subsection", exact: true })
        .click();
      await section
        .getByRole("button", { name: "Add chart", exact: true })
        .click();
      const unfinished = section.locator(".chart-editor").last();
      await unfinished
        .getByLabel("Chart title", { exact: true })
        .fill("Missing figure");
      const before = await head();
      await dialog
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await dialog
        .getByRole("alert")
        .getByText(/Attach the figure/)
        .waitFor();
      assert.equal((await head()).id, before.id);
      await unfinished
        .getByRole("button", { name: "Remove chart", exact: true })
        .click();
      await dialog
        .getByLabel("Summary", { exact: true })
        .fill("Keep this unsaved explanation");
      await api(
        `papers/${pid}/changes/`,
        "POST",
        {
          branch,
          expected_head: before.id,
          note: "Concurrent content edit",
          command: {
            type: "metadata",
            title: before.state.title,
            description: "Changed content while the experiment editor is open",
          },
        },
        crypto.randomUUID(),
      );
      const advanced = await head();
      await dialog
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await page.getByRole("button", { name: "Close conflict review" }).click();
      await dialog
        .getByRole("alert")
        .getByText(/branch changed/i)
        .waitFor();
      assert.equal(
        await dialog.getByLabel("Summary", { exact: true }).inputValue(),
        "Keep this unsaved explanation",
      );
      assert.equal((await head()).id, advanced.id);
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
    },
  );

  await check(
    "chart display and subsection editing fit the mobile viewport",
    async () => {
      await refresh();
      await page.setViewportSize({ width: 390, height: 844 });
      await waitFigures(card(), 2);
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await card().screenshot({
        path: resolve(output, "experiment-charts-mobile.png"),
      });
      await card()
        .getByRole("button", { name: "Edit experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Edit experiment",
        exact: true,
      });
      await dialog
        .locator(".subsection-editor")
        .first()
        .getByRole("button", { name: "Edit subsection", exact: true })
        .click();
      assert.ok(
        await dialog.evaluate(
          (element) => element.scrollWidth <= element.clientWidth + 1,
        ),
      );
      await dialog.screenshot({
        path: resolve(output, "experiment-chart-editor-mobile.png"),
      });
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );
  await tableBrowserChecks({
    page,
    api,
    pid,
    output,
    check,
    app,
    runtime,
    python,
  });
}
