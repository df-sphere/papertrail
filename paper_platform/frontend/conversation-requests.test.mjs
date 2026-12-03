import test from "node:test";
import assert from "node:assert/strict";
import {
  requestLabels,
  mergeRoomViews,
  addressedComments,
} from "./src/conversationRequests.ts";

test("request choices include every addressed comment in order, excluding General and resolved conversations", () => {
  const comments = [
    { id: "general", body: "Shared note" },
    { id: "human", body: "Check result" },
    { id: "agent", body: "Reproduce result" },
  ];
  const thread = {
    resolved: false,
    comments,
    tagged_comment_ids: ["agent", "human", "missing", "human"],
  };
  assert.deepEqual(addressedComments(thread), comments.slice(1));
  assert.deepEqual(addressedComments({ ...thread, resolved: true }), []);
  assert.deepEqual(
    addressedComments({ ...thread, tagged_comment_ids: [] }),
    [],
  );
});

test("General replies cannot remove direct or owned-agent request labels", () => {
  assert.deepEqual(requestLabels({ tagged: false }), []);
  const tags = {
    tagged: true,
    tagged_user: true,
    tagged_agents: [
      { kind: "agent", name: "Researcher", label: "Researcher (alice)" },
    ],
  };
  assert.deepEqual(requestLabels(tags), [
    "Tagged you",
    "Tagged your agent: Researcher",
  ]);
  assert.deepEqual(requestLabels(tags, "alice"), [
    "Tagged alice",
    "Tagged alice’s agent: Researcher",
  ]);
});

test("pending and newer visibility writes win over overlapping polls without losing replies", () => {
  const rows = [
    { id: "first", expanded: true, body: "New reply" },
    { id: "second", expanded: true },
  ];
  const writes = new Map([
    ["first", { expanded: false, sequence: 3, pending: true }],
  ]);
  assert.deepEqual(mergeRoomViews(rows, writes, 5), [
    { id: "first", expanded: false, body: "New reply" },
    rows[1],
  ]);
  writes.set("first", { expanded: false, sequence: 6, pending: false });
  assert.equal(mergeRoomViews(rows, writes, 5)[0].expanded, false);
  // A later read may reflect a choice saved on another device.
  assert.equal(mergeRoomViews(rows, writes, 6)[0].expanded, true);
  assert.equal(rows[0].expanded, true);
});
