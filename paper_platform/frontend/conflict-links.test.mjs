import { test } from "node:test";
import assert from "node:assert/strict";
import { readConflictLink, conflictLocation } from "./src/conflictLinks.ts";

const review = {
  paper_id: "00000000-0000-0000-0000-000000000001",
  id: "00000000-0000-0000-0000-000000000002",
};
test("review links round-trip without replacing unrelated location state", () => {
  const path = conflictLocation(
    "http://localhost:8766/?filter=open#details",
    review,
  );
  assert.deepEqual(
    readConflictLink(new URL(path, "http://localhost").search),
    review,
  );
  assert.equal(
    conflictLocation("http://localhost" + path, null),
    "/?filter=open#details",
  );
});
test("normal entry has no review; partial, duplicate and malformed identifiers are rejected", () => {
  assert.equal(readConflictLink("?filter=open"), null);
  for (const search of [
    "?paper=" + review.paper_id,
    "?conflict=" + review.id,
    `?paper=${review.paper_id}&conflict=../../account/`,
    `?paper=${review.paper_id}&conflict=${review.id}&conflict=${review.id}`,
    `?paper=${review.paper_id}&paper=${review.paper_id}&conflict=${review.id}`,
  ]) {
    assert.throws(() => readConflictLink(search), /invalid/);
  }
});
