import assert from "node:assert/strict";
import test from "node:test";
import {
  evidenceValidation,
  moveItem,
  pendingUploads,
  readEvidenceFile,
} from "./src/evidence.ts";

const asset = {
  sha256: "a".repeat(64),
  name: "chart.png",
  media_type: "image/png",
  size: 4,
};
const recipe = {
  title: "Curves",
  command: "python plot.py",
  environment: "Python 3.13",
  parameters: "",
  files: [
    { ...asset, name: "plot.py", role: "script" },
    { ...asset, name: "data.csv", role: "input" },
  ],
  references: [],
};
function fixture() {
  return {
    subsections: [
      {
        id: "section",
        title: "Results",
        explanation: "",
        charts: [
          {
            id: "chart",
            title: "Loss",
            explanation: "",
            figure: { ...asset },
            reproduction_id: "recipe",
          },
        ],
      },
    ],
    reproductions: { recipe: structuredClone(recipe) },
  };
}

test("charts require both their figure and a linked script/input recipe", () => {
  const evidence = fixture();
  assert.equal(evidenceValidation(evidence), null);
  evidence.subsections[0].charts[0].figure = null;
  assert.match(evidenceValidation(evidence), /Attach the figure/);
  evidence.subsections[0].charts[0].figure = asset;
  evidence.reproductions.recipe.files =
    evidence.reproductions.recipe.files.filter((f) => f.role !== "script");
  assert.match(evidenceValidation(evidence), /producing script/);
  evidence.reproductions.recipe.files = [{ ...asset, role: "script" }];
  assert.match(evidenceValidation(evidence), /input data/);
  evidence.reproductions.recipe.references = [
    {
      location: "/cluster/data.csv",
      description: "Input version",
      sha256: "b".repeat(64),
    },
  ];
  assert.equal(evidenceValidation(evidence), null);
});

test("reordering is immutable and text-only subsections need no dummy files", () => {
  const first = { id: "first" },
    second = { id: "second" },
    items = [first, second];
  assert.deepEqual(moveItem(items, 0, 1), [second, first]);
  assert.deepEqual(items, [first, second]);
  assert.deepEqual(moveItem(items, 0, -1), items);
  assert.equal(
    evidenceValidation({
      subsections: [{ title: "Method", charts: [] }],
      reproductions: {},
    }),
    null,
  );
});

test("removed charts do not publish abandoned uploads and shared files upload once", () => {
  const evidence = fixture();
  const used = { sha256: asset.sha256, content_base64: "dGVzdA==" };
  const abandoned = { sha256: "b".repeat(64), content_base64: "dGVzdA==" };
  const uploads = { [used.sha256]: used, [abandoned.sha256]: abandoned };
  assert.deepEqual(pendingUploads(evidence, uploads), [used]);
  evidence.subsections[0].charts = [];
  evidence.reproductions = {};
  assert.deepEqual(pendingUploads(evidence, uploads), []);
});

test("file fingerprints follow bytes and unsafe or oversized uploads fail before save", async () => {
  const file = new File(["hello"], "input.csv", { type: "text/csv" });
  const { asset, upload } = await readEvidenceFile(file);
  assert.equal(
    asset.sha256,
    "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
  );
  assert.equal(upload.content_base64, "aGVsbG8=");
  assert.equal(asset.media_type, "application/octet-stream");
  await assert.rejects(
    readEvidenceFile(new File(["data"], "../input.csv")),
    /Rename/,
  );
  await assert.rejects(readEvidenceFile(new File([], "empty.csv")), /nonempty/);
  await assert.rejects(
    readEvidenceFile(
      new File([new Uint8Array(4 * 1024 * 1024 + 1)], "large.csv"),
    ),
    /4 MB/,
  );
});
