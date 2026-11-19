import { test } from "node:test";
import assert from "node:assert/strict";
import { pageText, editablePdfText } from "./src/manuscriptText.ts";
import { escapeLatex, toLatex, sourceDiff } from "./src/latexSource.ts";

test("PDF text is escaped before insertion into a complete LaTeX document", () => {
  const text = String.raw`50% of $x$ & \input{/etc/passwd} # _ ~ ^`;
  const converted = toLatex(text);
  assert.ok(converted.startsWith("\\documentclass{article}"));
  assert.ok(converted.includes("\\title{\\papertitle}"));
  assert.ok(converted.includes(escapeLatex(text)));
  assert.ok(!converted.includes("\\input{/etc/passwd}"));
  assert.ok(converted.endsWith("\\end{document}"));
});
test("Markdown headings and emphasis convert while TeX characters remain literal", () => {
  const converted = toLatex(
    "## Results & limits\nA **strong** *claim*: 5%",
    true,
  );
  assert.ok(converted.includes("\\section{Results \\& limits}"));
  assert.ok(converted.includes("\\textbf{strong} \\textit{claim}: 5\\%"));
});
test("diff preserves unchanged context and identifies title, insertion and deletion", () => {
  const before = {
    format: "latex",
    title: "Old title",
    body: "same\nremove\nend",
  };
  const after = { ...before, title: "New title", body: "same\nadded\nend" };
  const diff = sourceDiff(before, after);
  assert.deepEqual(
    diff.filter((l) => l.kind === "removed").map((l) => l.text),
    ["Title: Old title", "remove"],
  );
  assert.deepEqual(
    diff.filter((l) => l.kind === "added").map((l) => l.text),
    ["Title: New title", "added"],
  );
  assert.deepEqual(
    diff.filter((l) => l.kind !== "added").map((l) => l.text),
    ["Title: Old title", "Format: latex", "", "same", "remove", "end"],
  );
  assert.ok(sourceDiff(before, before).every((l) => l.kind === "same"));
});
test("diff records format conversion and trailing newline changes", () => {
  const diff = sourceDiff(
    { format: "markdown", title: "T", body: "text" },
    { format: "latex", title: "T", body: "text\n" },
  );
  assert.deepEqual(
    diff.filter((l) => l.kind === "added").map((l) => l.text),
    ["Format: latex", ""],
  );
});

test("PDF line breaks and marked-content items preserve visible text", () => {
  const item = (str, y, hasEOL = false) => ({
    str,
    transform: [1, 0, 0, 1, 0, y],
    hasEOL,
  });
  assert.equal(
    pageText([
      { type: "beginMarkedContent" },
      item("Visible", 100),
      item("text", 100, true),
      item("Next paragraph", 80, true),
    ]),
    "Visible text\nNext paragraph",
  );
});
test("a wrapped manuscript title is populated once, independently of workspace metadata", () => {
  const result = editablePdfText(
    [
      "WORKING PAPER\nMeasuring urban\ncanopy cooling\nAlice and Sam\nAbstract\nThe actual paper text.",
    ],
    "Changed workspace title",
    "Measuring urban canopy cooling",
  );
  assert.equal(result.title, "Measuring urban canopy cooling");
  assert.equal(
    result.body,
    "WORKING PAPER\nAlice and Sam\nAbstract\nThe actual paper text.",
  );
});
test("a known workspace title can be separated without PDF metadata", () => {
  assert.deepEqual(
    editablePdfText(["Paper title\n\nBody text."], "Paper title"),
    { title: "Paper title", body: "Body text." },
  );
});
test("unknown PDF metadata never removes manuscript text or invents its title", () => {
  assert.deepEqual(
    editablePdfText(
      ["Printed heading\nBody text."],
      "Workspace title",
      "Unrelated metadata",
    ),
    { title: "Workspace title", body: "Printed heading\nBody text." },
  );
});
test("title removal retains later pages and repeated title references in body", () => {
  assert.deepEqual(
    editablePdfText(
      ["A study\nIntroduction", "Discussion\nA study\nReferences"],
      "A study",
    ),
    {
      title: "A study",
      body: "Introduction\n\nDiscussion\nA study\nReferences",
    },
  );
});
test("a title substring inside a paragraph is not stripped", () => {
  assert.equal(
    editablePdfText(
      ["A study of temperature considers many factors."],
      "A study",
    ).body,
    "A study of temperature considers many factors.",
  );
});
test("empty and oversized extraction report useful errors", () => {
  assert.throws(() => editablePdfText([" \n "], "Title"), /no selectable text/);
  assert.throws(
    () => editablePdfText(["x".repeat(100001)], "Title"),
    /100,000-character/,
  );
});
