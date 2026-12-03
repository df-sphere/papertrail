import test from "node:test";
import assert from "node:assert/strict";
import { parsePdfZoom, stepPdfZoom } from "./src/pdfZoom.ts";
import { paperPdfName, pdfDownloadUrl } from "./src/paperFile.ts";

test("PDF zoom accepts bounded integer percentages and rejects incomplete or ambiguous input", () => {
  for (const [text, value] of [
    ["25", 25],
    ["100", 100],
    ["137", 137],
    [" 300 ", 300],
  ])
    assert.equal(parsePdfZoom(text), value);
  for (const text of [
    "",
    "24",
    "301",
    "NaN",
    "Infinity",
    "1e2",
    "100.5",
    "-25",
    "100%",
  ])
    assert.equal(parsePdfZoom(text), null);
  assert.equal(stepPdfZoom(137, 1), 147);
  assert.equal(stepPdfZoom(137, -1), 127);
  assert.equal(stepPdfZoom(295, 1), 300);
  assert.equal(stepPdfZoom(25, -1), 25);
});
test("PDF names retain stable numbers and safely shorten titles", () => {
  assert.equal(
    paperPdfName(12, "Density functional theory"),
    "paper_12_density-functional-theory.pdf",
  );
  assert.equal(paperPdfName(12, "Café / DFT: α?"), "paper_12_cafe-dft.pdf");
  assert.equal(paperPdfName(12, '../\\\r\n" 中文'), "paper_12.pdf");
  assert.equal(
    paperPdfName(12, "x".repeat(100)),
    "paper_12_" + "x".repeat(64) + ".pdf",
  );
  assert.equal(paperPdfName(12, "New title"), "paper_12_new-title.pdf");
});
test("PDF download URLs request attachments and preserve proposal revision parameters", () => {
  assert.equal(
    pdfDownloadUrl("/api/papers/id/artifacts/hash/"),
    "/api/papers/id/artifacts/hash/?download=1",
  );
  assert.equal(
    pdfDownloadUrl("/api/papers/id/staging/d/artifacts/hash/?revision=3"),
    "/api/papers/id/staging/d/artifacts/hash/?revision=3&download=1",
  );
  assert.equal(
    pdfDownloadUrl("blob:http://localhost/123"),
    "blob:http://localhost/123",
  );
});

test("requested PDF label stays attached to the same revision URL", () => {
  assert.equal(
    pdfDownloadUrl(
      "/api/papers/id/artifacts/hash/?revision=2",
      "paper_7_renamed.pdf",
    ),
    "/api/papers/id/artifacts/hash/?revision=2&download=1&name=paper_7_renamed.pdf",
  );
});
