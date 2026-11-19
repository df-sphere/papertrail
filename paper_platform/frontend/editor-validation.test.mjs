import test from "node:test";
import assert from "node:assert/strict";
import {
  hasManuscriptChanges,
  manuscriptProblem,
  branchProblem,
} from "./src/editorValidation.ts";

test("converted PDF source is a publishable change even when restored to its opening text", () => {
  const draft = {
    format: "latex",
    title: "Paper",
    body: "\\documentclass{article}\nText",
  };
  assert.equal(hasManuscriptChanges("Paper", undefined, draft), true);
  assert.equal(hasManuscriptChanges("Paper", draft, { ...draft }), false);
  assert.equal(hasManuscriptChanges("Old metadata title", draft, draft), true);
  assert.equal(
    hasManuscriptChanges("Paper", draft, {
      ...draft,
      body: draft.body + "\nNew text",
    }),
    true,
  );
  assert.equal(
    hasManuscriptChanges("Paper", draft, {
      ...draft,
      title: "Corrected title",
    }),
    true,
  );
});

test("publication comparison uses server title and line-ending normalization", () => {
  const saved = { format: "latex", title: "Paper", body: "\nText\n" };
  assert.equal(
    hasManuscriptChanges("Paper", saved, {
      ...saved,
      title: " Paper ",
      body: "\r\nText\r\n",
    }),
    false,
  );
  assert.equal(
    hasManuscriptChanges("Paper", saved, { ...saved, body: "Text\n" }),
    true,
  );
});

test("incomplete manuscripts and invalid destinations have actionable validation messages", () => {
  assert.match(
    manuscriptProblem({ format: "latex", title: " ", body: "Text" }),
    /title/,
  );
  assert.match(
    manuscriptProblem({ format: "latex", title: "Paper", body: "\n " }),
    /manuscript text/,
  );
  assert.equal(
    manuscriptProblem({ format: "latex", title: "Paper", body: "Text" }),
    "",
  );
  assert.equal(branchProblem(false, "", []), "");
  assert.equal(branchProblem(true, "draft/corrected_paper", []), "");
  assert.equal(branchProblem(true, "", []), "Enter a name for the new branch.");
  for (const name of [
    "draft//x",
    "draft/../x",
    "draft/./x",
    "bad name",
    "draft/",
  ])
    assert.match(branchProblem(true, name, []), /Use a branch name/);
  assert.match(branchProblem(true, "review/test", []), /merge proposals/);
  assert.match(
    branchProblem(true, "draft/existing", ["draft/existing"]),
    /already exists/,
  );
});
