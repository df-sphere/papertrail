import test from "node:test";
import assert from "node:assert/strict";
import { textMatches } from "./src/textSearch.ts";
import { lineForPage, lineRange } from "./src/previewNavigation.ts";

test("find is literal, case insensitive, repeated and whitespace tolerant", () => {
  assert.deepEqual(textMatches("a+b A+B ab", "a+b"), [
    { start: 0, end: 3 },
    { start: 4, end: 7 },
  ]);
  assert.deepEqual(textMatches("line\n  break line break", "line break"), [
    { start: 0, end: 12 },
    { start: 13, end: 23 },
  ]);
  assert.deepEqual(textMatches("\\section{x} [a]", "\\section{x}"), [
    { start: 0, end: 11 },
  ]);
  assert.deepEqual(textMatches("anything", "   "), []);
  assert.deepEqual(textMatches("anything", "missing"), []);
});

test("find offsets refer to original text after Unicode and surrogate pairs", () => {
  const text = "İ😀 ALPHA alpha";
  assert.deepEqual(textMatches(text, "alpha"), [
    { start: 4, end: 9 },
    { start: 10, end: 15 },
  ]);
  assert.deepEqual(textMatches("α 😀 α", "α"), [
    { start: 0, end: 1 },
    { start: 5, end: 6 },
  ]);
});

test("reverse page navigation chooses first valid source line and never guesses absent pages", () => {
  const map = [
    { line: 18, page: 2 },
    { line: 8, page: 2 },
    { line: 0, page: 2 },
    { line: NaN, page: 2 },
    { line: 5, page: 1 },
  ];
  assert.equal(lineForPage(map, 2), 8);
  assert.equal(lineForPage(map, 3), null);
  assert.equal(lineForPage([], 1), null);
});

test("source line selection preserves exact offsets and safely clamps outside document", () => {
  assert.deepEqual(lineRange("one\nα😀\nlast", 2), { start: 4, end: 7 });
  assert.deepEqual(lineRange("one\nα😀\nlast", 99), { start: 8, end: 12 });
  assert.deepEqual(lineRange("one\n", 2), { start: 4, end: 4 });
  assert.deepEqual(lineRange("", 1), { start: 0, end: 0 });
});
