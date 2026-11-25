import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { execFileSync } from "node:child_process";

export async function tableBrowserChecks({
  page,
  api,
  pid,
  output,
  check,
  app,
  runtime,
  python,
}) {
  const sourceBranch = "draft/chart-evidence",
    branch = "draft/native-tables";
  const source = await api(
    `papers/${pid}/?branch=${encodeURIComponent(sourceBranch)}`,
  );
  const ex = Object.values(source.state.experiments).find(
    (ex) => ex.title === "Updated chart experiment",
  );
  const card = () => page.locator(`[data-experiment-id="${ex.id}"]`);
  const head = () => api(`papers/${pid}/?branch=${encodeURIComponent(branch)}`);
  await api(
    `papers/${pid}/branches/`,
    "POST",
    {
      name: branch,
      from_branch: sourceBranch,
      base_commit: source.id,
      expected_head: source.id,
      note: "Test table workflows",
    },
    crypto.randomUUID(),
  );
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
  await page.setViewportSize({ width: 1500, height: 1100 });
  await refresh();
  await page.getByLabel("Workspace branch").selectOption(branch);
  await card()
    .getByRole("button", { name: "Edit experiment", exact: true })
    .waitFor();
  const csvFile = resolve(runtime, "table-summary.csv");
  execFileSync(python, [
    resolve(app, "examples/charts/summarize_demo.py"),
    "--input",
    resolve(app, "examples/charts/results.csv"),
    "--output",
    csvFile,
  ]);
  const csv = readFileSync(csvFile, "utf8");
  let first, edited, tableId;
  const tableCard = () => card().locator(`[data-table-id="${tableId}"]`);
  async function edit() {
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
    return dialog;
  }
  async function save(dialog, note) {
    await dialog.getByLabel("Commit comment", { exact: true }).fill(note);
    const waiting = page.waitForResponse(
      (r) => r.url().endsWith("/experiments/") && r.status() === 200,
    );
    await dialog
      .getByRole("button", { name: "Save to workspace", exact: true })
      .click();
    const result = await (await waiting).json();
    await dialog.waitFor({ state: "detached" });
    return result;
  }
  async function download(button) {
    const waiting = page.waitForEvent("download");
    await button.click();
    const file = await waiting;
    return readFileSync(await file.path(), "utf8");
  }
  async function setIndividualPreviews(expanded) {
    for (const preview of await card().locator(".evidence-preview").all()) {
      const button = preview.getByRole("button", {
        name: expanded ? /^Expand (?!preview:)/ : /^Collapse /,
      });
      if (await button.count()) await button.click();
    }
  }
  await check(
    "paired figures start compact, have only individual controls, and display changes publish nothing",
    async () => {
      const before = await head();
      const figures = card().locator(".experiment-chart");
      assert.equal(
        await page
          .getByRole("button", { name: /^(Expand|Collapse) all$/ })
          .count(),
        0,
      );
      assert.equal(await figures.count(), 2);
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        0,
      );
      const a = await figures.nth(0).boundingBox(),
        b = await figures.nth(1).boundingBox();
      await page.waitForFunction(
        (id) =>
          [
            ...document.querySelectorAll(
              `[data-experiment-id="${id}"] .chart-figure canvas`,
            ),
          ].every((canvas) => canvas.width > 600),
        ex.id,
      );
      const originalCanvas = await figures
        .first()
        .locator("canvas")
        .boundingBox();
      assert.ok(Math.abs(a.y - b.y) < 3 && a.x < b.x && a.width < 600);
      await figures
        .first()
        .getByRole("button", { name: /^Expand preview:/ })
        .click();
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        1,
      );
      assert.ok((await figures.first().boundingBox()).width > a.width * 1.6);
      await figures
        .nth(1)
        .getByRole("button", { name: /^Expand (?!preview:)/ })
        .click();
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        2,
      );
      await figures
        .first()
        .getByRole("button", { name: /^Collapse / })
        .click();
      assert.equal(
        await figures.nth(1).locator('button[aria-expanded="true"]').count(),
        1,
        "Collapsing one figure leaves the other expanded",
      );
      await figures
        .nth(1)
        .getByRole("button", { name: /^Collapse / })
        .click();
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        0,
      );
      for (const figure of await figures.all()) {
        const box = await figure.boundingBox();
        const canvas = await figure.locator("canvas").boundingBox();
        assert.ok(
          Math.abs(box.width - a.width) < 2,
          "Individual Collapse restores the original compact card width",
        );
        assert.ok(
          canvas.height <= 210 && canvas.width <= originalCanvas.width + 2,
          JSON.stringify({ originalCanvas, canvas, box }),
        );
      }
      await figures
        .first()
        .getByRole("button", { name: /^Expand preview:/ })
        .focus();
      await page.keyboard.press("Enter");
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        1,
      );
      await figures
        .first()
        .getByRole("button", { name: /^Collapse / })
        .click();
      assert.equal((await head()).id, before.id);
    },
  );
  await check(
    "CSV table import, generated recipe and units save alongside paired charts in one commit",
    async () => {
      const before = await head(),
        dialog = await edit();
      const section = dialog.locator(".subsection-editor").first();
      await section
        .getByRole("button", { name: "Add table", exact: true })
        .click();
      const editor = section.locator(".table-editor");
      await editor
        .getByLabel("Table title", { exact: true })
        .fill("Synthetic summary table");
      await editor
        .getByLabel("Table explanation", { exact: true })
        .fill("Invented final values for interface testing.");
      await editor
        .getByLabel("Import or replace CSV", { exact: true })
        .setInputFiles(csvFile);
      await editor.getByLabel("Column 3 name", { exact: true }).waitFor();
      await editor
        .getByLabel("Column 3 unit", { exact: true })
        .fill("fraction");
      await editor
        .getByLabel("Imported data type", { exact: true })
        .selectOption("generated");
      await editor
        .getByLabel("Table reproduction recipe", { exact: true })
        .selectOption({ label: "Shared synthetic recipe" });
      await dialog
        .getByRole("button", { name: "View diff", exact: true })
        .click();
      assert.match(
        await dialog.getByLabel("Experiment diff").textContent(),
        /Synthetic summary table/,
      );
      assert.equal((await head()).id, before.id);
      first = await save(dialog, "Add editable generated table");
      assert.equal(first.sequence, before.sequence + 1);
      const table =
        first.state.experiments[ex.id].evidence.subsections[0].tables[0];
      tableId = table.id;
      assert.equal(table.source.csv, csv);
      assert.equal(table.columns[2].unit, "fraction");
      assert.equal(table.rows[0][1], "0.54");
      await tableCard()
        .getByText(/Imported generated output/)
        .waitFor();
      assert.equal(
        await tableCard().locator(".evidence-preview.compact").count(),
        1,
      );
      assert.equal(
        await card()
          .getByRole("heading", { name: "Scripts & inputs", exact: true })
          .count(),
        1,
      );
      await card().screenshot({
        path: resolve(output, "tables-compact-desktop.png"),
      });
      await tableCard()
        .getByRole("button", { name: /^Expand (?!preview:)/ })
        .click();
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        1,
        "Expanding a table leaves figures compact",
      );
      await setIndividualPreviews(true);
      assert.equal(
        await card().locator(".evidence-preview.expanded").count(),
        3,
      );
      await card().screenshot({
        path: resolve(output, "tables-expanded-desktop.png"),
      });
      await setIndividualPreviews(false);
    },
  );
  await check(
    "cell, row and column edits retain original CSV, show manual-change status, and download current values",
    async () => {
      const dialog = await edit(),
        editor = dialog.locator(".table-editor");
      await editor
        .getByLabel("Row 1 column 2", { exact: true })
        .fill("0.500000000000000001");
      await editor
        .getByRole("button", { name: "Add row", exact: true })
        .click();
      await editor
        .getByLabel("Row 3 column 1", { exact: true })
        .fill("Manual control");
      await editor.getByLabel("Row 3 column 2", { exact: true }).fill("001");
      await editor
        .getByRole("button", { name: "Add column", exact: true })
        .click();
      await editor.getByLabel("Column 4 name", { exact: true }).fill("Note");
      await editor
        .getByLabel("Row 1 column 4", { exact: true })
        .fill("Manual adjustment");
      await editor
        .getByRole("button", { name: "Remove column 4", exact: true })
        .click();
      await editor
        .getByRole("button", { name: "Move row 3 up", exact: true })
        .click();
      await editor
        .getByRole("button", { name: "Remove row 2", exact: true })
        .click();
      await editor
        .getByText("Manually modified since CSV import", { exact: true })
        .waitFor();
      await dialog
        .getByRole("button", { name: "View diff", exact: true })
        .click();
      assert.match(
        await dialog.getByLabel("Experiment diff").textContent(),
        /0.500000000000000001/,
      );
      edited = await save(
        dialog,
        "Correct table values while retaining imported output",
      );
      await tableCard()
        .getByText(/Manually modified/)
        .waitFor();
      const currentCSV = await download(
        tableCard().getByRole("button", {
          name: "Download table CSV",
          exact: true,
        }),
      );
      assert.match(currentCSV, /0.500000000000000001/);
      assert.equal(
        await download(
          tableCard().getByRole("button", {
            name: "Original CSV",
            exact: true,
          }),
        ),
        csv,
      );
    },
  );
  await check(
    "historical table views restore old values and sources without altering later edits",
    async () => {
      await page.getByLabel("Workspace revision").selectOption(first.id);
      await tableCard()
        .getByText(/Imported generated output/)
        .waitFor();
      assert.equal(
        await card()
          .getByRole("button", { name: "Edit experiment", exact: true })
          .count(),
        0,
      );
      assert.match(
        await download(
          tableCard().getByRole("button", {
            name: "Download table CSV",
            exact: true,
          }),
        ),
        /Baseline,0.54,0.79/,
      );
      assert.equal((await head()).id, edited.id);
      await page.getByLabel("Workspace revision").selectOption("");
      await tableCard()
        .getByText(/Manually modified/)
        .waitFor();
    },
  );
  await check(
    "invalid CSV and stale table saves preserve the existing table and unsaved edits",
    async () => {
      const before = await head(),
        dialog = await edit(),
        editor = dialog.locator(".table-editor");
      await editor
        .getByLabel("Import or replace CSV", { exact: true })
        .setInputFiles({
          name: "invalid.csv",
          mimeType: "text/csv",
          buffer: Buffer.from("a,b\n1\n"),
        });
      await editor.getByRole("alert").waitFor();
      assert.equal(
        await editor.getByLabel("Row 1 column 2", { exact: true }).inputValue(),
        "0.500000000000000001",
      );
      await editor.getByLabel("Row 1 column 2", { exact: true }).fill("0.45");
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
            description: "Changed content while the table editor is open",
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
        .filter({ hasText: /branch changed/i })
        .waitFor();
      assert.equal(
        await editor.getByLabel("Row 1 column 2", { exact: true }).inputValue(),
        "0.45",
      );
      assert.equal((await head()).id, advanced.id);
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      await refresh();
    },
  );
  await check(
    "compact and expanded tables and table editor stay within the mobile viewport",
    async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await card().screenshot({
        path: resolve(output, "tables-compact-mobile.png"),
      });
      await tableCard()
        .getByRole("button", { name: /^Expand preview:/ })
        .click();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      const dialog = await edit();
      await dialog.locator(".table-editor").scrollIntoViewIfNeeded();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await dialog.screenshot({
        path: resolve(output, "table-editor-mobile.png"),
      });
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );
  await check(
    "removing a table saves a new revision and keeps it downloadable from history",
    async () => {
      const before = await head(),
        dialog = await edit();
      await dialog
        .getByRole("button", { name: "Remove table", exact: true })
        .click();
      const removed = await save(dialog, "Remove table from current workspace");
      assert.equal(removed.sequence, before.sequence + 1);
      assert.equal(
        removed.state.experiments[ex.id].evidence.subsections[0].tables.length,
        0,
      );
      await page.getByLabel("Workspace revision").selectOption(first.id);
      await tableCard().waitFor();
      assert.equal(
        await download(
          tableCard().getByRole("button", {
            name: "Original CSV",
            exact: true,
          }),
        ),
        csv,
      );
      await page.getByLabel("Workspace revision").selectOption("");
    },
  );
}
