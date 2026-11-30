import test from "node:test";
import assert from "node:assert/strict";
import {
  textIndex,
  findPassage,
  normalizeRect,
  rectBetween,
} from "./src/anchors.ts";

test("passage relocation retains Unicode offsets across ligatures and whitespace", () => {
  const raw = "Our  ﬁt\n improves accuracy by 15% over baseline.";
  const anchor = {
    quote: "fit improves accuracy by 15%",
    prefix: "Our",
    suffix: "over baseline.",
  };
  const match = findPassage([{ page: 3, text: raw }], anchor);
  assert.equal(match.page, 3);
  assert.equal(
    raw.slice(match.start, match.end),
    "ﬁt\n improves accuracy by 15%",
  );
  assert.equal(textIndex(" A\t B ").text, "A B");
});
test("repeated, changed and deleted passages never get an arbitrary new location", () => {
  const anchor = {
    quote: "15%",
    prefix: "accuracy by",
    suffix: "over baseline.",
  };
  const text = "accuracy by 15% over baseline.";
  assert.equal(
    findPassage(
      [
        { page: 1, text },
        { page: 2, text },
      ],
      anchor,
    ),
    null,
  );
  assert.equal(
    findPassage([{ page: 1, text: "accuracy by 10% over baseline." }], anchor),
    null,
  );
  assert.equal(
    findPassage([{ page: 1, text: "The result was removed." }], anchor),
    null,
  );
  assert.equal(
    findPassage([{ page: 1, text: "15% somewhere else" }], anchor),
    null,
  );
  assert.equal(
    findPassage(
      [
        { page: 1, text: "15% somewhere else" },
        { page: 2, text },
      ],
      anchor,
    ).page,
    2,
  );
});
test("page-normalized rectangles are independent of viewport zoom and reject empty selections", () => {
  const a = normalizeRect(
    { left: 120, top: 240, width: 80, height: 20 },
    { left: 20, top: 40, width: 400, height: 800 },
  );
  const b = normalizeRect(
    { left: 220, top: 440, width: 160, height: 40 },
    { left: 20, top: 40, width: 800, height: 1600 },
  );
  assert.deepEqual(a, b);
  for (const [key, value] of Object.entries({
    x: 0.25,
    y: 0.25,
    width: 0.2,
    height: 0.025,
  }))
    assert.ok(Math.abs(a[key] - value) < 1e-12);
  assert.equal(
    normalizeRect(
      { left: 0, top: 0, width: 0, height: 4 },
      { left: 0, top: 0, width: 10, height: 10 },
    ),
    null,
  );
  const rect = rectBetween({ x: 0.8, y: 0.9 }, { x: 0.1, y: 0.2 });
  assert.equal(rect.x, 0.1);
  assert.equal(rect.y, 0.2);
  assert.ok(Math.abs(rect.width - 0.7) < 1e-12);
});
