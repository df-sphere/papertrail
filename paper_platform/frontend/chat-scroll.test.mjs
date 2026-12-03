import test from "node:test";
import assert from "node:assert/strict";
import { isAtChatBottom, mergeRoomMessages } from "./src/chatScroll.ts";

const rows = (from, to) =>
  Array.from({ length: to - from + 1 }, (_, i) => ({
    id: String(from + i),
    sequence: from + i,
    body: `Message ${from + i}`,
  }));

test("follow only the bottom, tolerating fractional scroll coordinates and short chats", () => {
  assert.equal(
    isAtChatBottom({ scrollHeight: 1000, clientHeight: 300, scrollTop: 699.5 }),
    true,
  );
  assert.equal(
    isAtChatBottom({ scrollHeight: 1000, clientHeight: 300, scrollTop: 660 }),
    false,
  );
  assert.equal(
    isAtChatBottom({ scrollHeight: 200, clientHeight: 300, scrollTop: 0 }),
    true,
  );
});

test("sending retains all loaded history and merges updated rows without duplicates", () => {
  const existing = rows(1, 80),
    incoming = rows(32, 81);
  incoming[0] = { ...incoming[0], body: "Updated message" };
  const result = mergeRoomMessages(existing, incoming);
  assert.equal(result.contiguous, true);
  assert.equal(result.items.length, 81);
  assert.deepEqual(result.items.slice(0, 31), existing.slice(0, 31));
  assert.equal(result.items[31].body, "Updated message");
  assert.equal(existing[31].body, "Message 32");
});

test("a historical window stays intact when newer messages have a gap", () => {
  const existing = rows(1, 50);
  assert.deepEqual(mergeRoomMessages(existing, rows(80, 129)), {
    items: existing,
    contiguous: false,
  });
  assert.equal(mergeRoomMessages(existing, rows(51, 100)).items.length, 100);
});

test("filtered mention windows allow sequence gaps and retain older matching messages", () => {
  const result = mergeRoomMessages(rows(1, 2), rows(90, 91), true);
  assert.equal(result.contiguous, true);
  assert.deepEqual(
    result.items.map((m) => m.sequence),
    [1, 2, 90, 91],
  );
});

test("empty results preserve loaded history and initial loads accept the latest page", () => {
  const existing = rows(50, 99);
  assert.deepEqual(mergeRoomMessages(existing, []), {
    items: existing,
    contiguous: true,
  });
  assert.deepEqual(mergeRoomMessages([], existing), {
    items: existing,
    contiguous: true,
  });
});
