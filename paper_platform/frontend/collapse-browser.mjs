import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";

export async function collapseBrowserChecks({ page, api, pid, output, check }) {
  await page.getByLabel("Selected paper").selectOption(pid);
  await page.getByLabel("Workspace branch").selectOption("demo/charts");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Experiments", exact: true })
    .click();
  const before = await api(`papers/${pid}/?branch=demo%2Fcharts`);
  assert.equal(
    await page.getByRole("button", { name: /^(Expand|Collapse) all$/ }).count(),
    0,
  );
  const measurements = [];
  for (const width of [1500, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const title of [
      "Synthetic chart editing example",
      "Two charts and an editable table",
    ]) {
      await check(
        `${width}px: ${title} collapses to its original figure size`,
        async () => {
          const card = page.locator(".experiment.card").filter({
            has: page.getByRole("heading", { name: title, exact: true }),
          });
          await card.waitFor();
          await page.waitForFunction((title) => {
            const card = [
              ...document.querySelectorAll(".experiment.card"),
            ].find((card) => card.querySelector("h3")?.textContent === title);
            return (
              card &&
              [...card.querySelectorAll("canvas")].length === 2 &&
              [...card.querySelectorAll("canvas")].every(
                (canvas) => canvas.width > 600,
              ) &&
              !card.textContent.includes("Rendering chart")
            );
          }, title);
          async function dimensions() {
            return card
              .locator(".chart-figure canvas")
              .evaluateAll((canvases) =>
                canvases.map((canvas) => {
                  const rect = canvas.getBoundingClientRect(),
                    figure = canvas.closest(".evidence-preview");
                  return {
                    width: rect.width,
                    height: rect.height,
                    className: figure.className,
                    maxHeight: getComputedStyle(canvas).maxHeight,
                  };
                }),
              );
          }
          const compact = await dimensions();
          const figures = card.locator(".experiment-chart");
          for (let repeat = 0; repeat < 6; repeat++) {
            const figure = figures.nth(repeat % 2);
            await figure
              .getByRole("button", { name: /^Expand (?!preview:)/ })
              .click();
            assert.equal(
              await card.locator(".evidence-preview.expanded").count(),
              1,
            );
            const large = await dimensions();
            await figure.getByRole("button", { name: /^Collapse / }).click();
            const collapsed = await dimensions();
            measurements.push({
              title,
              width,
              repeat,
              compact,
              large,
              collapsed,
            });
            writeFileSync(
              resolve(output, "collapse-dimensions.json"),
              JSON.stringify(measurements, null, 2),
            );
            assert.equal(
              await card.locator(".evidence-preview.expanded").count(),
              0,
            );
            collapsed.forEach((box, index) => {
              assert.ok(
                Math.abs(box.width - compact[index].width) < 2,
                JSON.stringify(measurements.at(-1)),
              );
              assert.ok(
                Math.abs(box.height - compact[index].height) < 2,
                JSON.stringify(measurements.at(-1)),
              );
              assert.ok(box.height <= 210, JSON.stringify(box));
            });
          }
          await card.screenshot({
            path: resolve(
              output,
              `collapse-${width}-${title.startsWith("Two") ? "paired" : "separate"}.png`,
            ),
          });
        },
      );
    }
  }
  assert.equal(
    (await api(`papers/${pid}/?branch=demo%2Fcharts`)).id,
    before.id,
  );
}
