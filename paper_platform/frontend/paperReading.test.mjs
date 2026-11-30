import test from "node:test";
import assert from "node:assert/strict";
import { commentPageGroup, readingPage } from "./src/paperReading.ts";

test("page discussions use verified current locations, retaining general and uncertain groups", () => {
  const anchored = { id: "one", anchor: { page: 1 } };
  assert.equal(commentPageGroup({ id: "general" }, {}, 2), "general");
  assert.equal(commentPageGroup(anchored, {}, 1), "unlocated");
  for (const status of ["checking", "needs_review"])
    assert.equal(
      commentPageGroup(anchored, { one: { status, page: 1 } }, 1),
      "unlocated",
    );
  assert.equal(
    commentPageGroup(anchored, { one: { status: "exact", page: 1 } }, 1),
    "page",
  );
  const moved = { one: { status: "relocated", page: 3 } };
  assert.equal(commentPageGroup(anchored, moved, 1), "other_page");
  assert.equal(commentPageGroup(anchored, moved, 3), "page");
});

test("continuous reading follows the most visible page and handles different page heights", () => {
  const pages = [
    { page: 1, top: -800, bottom: 200 },
    { page: 2, top: 224, bottom: 724 },
    { page: 3, top: 748, bottom: 1848 },
  ];
  assert.equal(readingPage(pages, 0, 850, 1), 2);
  assert.equal(readingPage(pages, 750, 1600, 2), 3);
  assert.equal(readingPage(pages, -700, 100, 2), 1);
});

test("page boundaries retain current page on ties or when nothing is visible", () => {
  const pages = [
    { page: 1, top: 0, bottom: 100 },
    { page: 2, top: 100, bottom: 200 },
  ];
  assert.equal(readingPage(pages, 50, 150, 2), 2);
  assert.equal(readingPage(pages, 50, 150, 1), 1);
  assert.equal(readingPage(pages, 210, 300, 2), 2);
  assert.equal(readingPage([], 0, 850, 3), 3);
});
