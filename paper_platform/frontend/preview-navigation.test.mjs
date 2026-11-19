import test from "node:test";
import assert from "node:assert/strict";
import { sourceLine, pageForLine } from "./src/previewNavigation.ts";

test("caret offsets count exact source lines, including leading blanks and Unicode", () => {
  const text = "\nα😀\nSecond\n";
  assert.equal(sourceLine(text, 0), 1);
  assert.equal(sourceLine(text, 4), 2);
  assert.equal(sourceLine(text, 5), 3);
  assert.equal(sourceLine(text, text.length), 4);
  assert.equal(sourceLine(text, -10), 1);
  assert.equal(sourceLine(text, 1000), 4);
});

test("page navigation uses the closest rendered source line and title page", () => {
  const map = [
    { line: 5, page: 1 },
    { line: 9, page: 2 },
    { line: 15, page: 3 },
  ];
  assert.equal(pageForLine(map, 9), 2);
  assert.equal(pageForLine(map, 10), 2);
  assert.equal(pageForLine(map, 7), 1);
  assert.equal(pageForLine(map, 100), 3);
  assert.equal(pageForLine(map, 0), 1);
  assert.equal(pageForLine([], 8), null);
  assert.equal(
    pageForLine([{ line: 9, page: -1 }, { line: 9, page: NaN }, ...map], 9),
    2,
  );
});
