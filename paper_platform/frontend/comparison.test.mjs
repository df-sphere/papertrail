import { test } from "node:test";
import assert from "node:assert/strict";
import { branchCommits, patchLineKind } from "./src/comparison.ts";

const commit = (id, branch, parents = []) => ({
  id,
  branch,
  parents,
  parent: parents[0] || null,
});
test("branch revision choices include inherited commits and every merge parent", () => {
  const records = [
    commit("merge", "master", ["main", "work", "review"]),
    commit("review", "review/proposal", ["work"]),
    commit("work", "draft", ["base"]),
    commit("main", "master", ["base"]),
    commit("other", "unrelated", ["base"]),
    commit("base", "master"),
  ];
  assert.deepEqual(
    branchCommits(records, "merge").map((r) => r.id),
    ["merge", "review", "work", "main", "base"],
  );
  assert.deepEqual(
    branchCommits(records, "work").map((r) => r.id),
    ["work", "base"],
  );
  assert.equal(branchCommits(records), records);
});
test("old commits beyond the first history page remain selectable", () => {
  const records = Array.from({ length: 151 }, (_, i) =>
    commit(String(i), i < 75 ? "master" : "draft", i ? [String(i - 1)] : []),
  ).reverse();
  assert.equal(branchCommits(records, "150").length, 151);
  assert.equal(branchCommits(records, "150").at(-1).id, "0");
});
test("diff headers and context remain distinct from additions and removals", () => {
  assert.equal(patchLineKind("--- a/manuscript.tex"), "file-header");
  assert.equal(patchLineKind("+++ b/manuscript.tex"), "file-header");
  assert.equal(patchLineKind("@@ -1,2 +1,2 @@"), "hunk");
  assert.equal(patchLineKind("+\\section{Revised}"), "added");
  assert.equal(patchLineKind("-Old body"), "removed");
  assert.equal(patchLineKind(" Unchanged body"), "same");
});
