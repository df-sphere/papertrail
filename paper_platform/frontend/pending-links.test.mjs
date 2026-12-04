import assert from "node:assert/strict";
import { test } from "node:test";
import {
  readPendingLink,
  matchesPendingFocus,
  clearPendingLocation,
} from "./src/pendingLinks.ts";
const paper = "11111111-1111-4111-8111-111111111111";
test("email links select a paper and stable comment/task identifier", () => {
  assert.deepEqual(readPendingLink(`?pending=${paper}&focus=comment%3Aabc`), {
    paper,
    focus: "comment:abc",
  });
  assert.equal(
    matchesPendingFocus(
      { id: "changed-thread-version", thread_id: "thread" },
      "thread",
    ),
    true,
  );
  assert.equal(matchesPendingFocus({ id: "task:123" }, "task:123"), true);
  assert.equal(matchesPendingFocus({ id: "other" }, "task:123"), false);
  assert.equal(matchesPendingFocus({ id: "" }, ""), false);
});
test("malformed or ambiguous email locations are ignored", () => {
  for (const value of [
    "",
    "?pending=../../account",
    `?pending=${paper}&pending=${paper}`,
    `?pending=${paper}&focus=${"x".repeat(241)}`,
  ])
    assert.equal(readPendingLink(value), null);
});
test("leaving email destination preserves unrelated review links", () => {
  assert.equal(
    clearPendingLocation(
      `https://example.org/?pending=${paper}&focus=abc&staging=xyz#view`,
    ),
    "/?staging=xyz#view",
  );
});
