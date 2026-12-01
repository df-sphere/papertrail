import assert from "node:assert/strict";
import test from "node:test";
import { previewStatus } from "./src/previewStatus.ts";

const state = {
  compiling: false,
  current: "new",
  rendered: "old",
  failed: "",
  hasPdf: true,
};

test("failed recompilation cannot label an old successful PDF as current", () => {
  assert.equal(
    previewStatus({ ...state, rendered: "new", failed: "new" }),
    "Compilation failed · preview not updated",
  );
  assert.equal(
    previewStatus({ ...state, failed: "new", hasPdf: false }),
    "Compilation failed · preview not updated",
  );
});

test("editing after a failure marks the old PDF stale until the new source renders", () => {
  assert.equal(
    previewStatus({ ...state, failed: "old" }),
    "Preview needs updating",
  );
  assert.equal(
    previewStatus({ ...state, failed: "old", rendered: "new" }),
    "Matches this draft",
  );
});

test("compilation in progress and published fallback remain distinct from a current draft", () => {
  assert.equal(
    previewStatus({ ...state, compiling: true, failed: "new" }),
    "Compiling current draft…",
  );
  assert.equal(
    previewStatus({ ...state, rendered: "", hasPdf: false }),
    "Published PDF · draft not compiled",
  );
});
