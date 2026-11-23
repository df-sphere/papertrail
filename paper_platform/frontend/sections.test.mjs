import test from "node:test";
import assert from "node:assert/strict";
import {
  orderedTabs,
  visibleTab,
  tabTarget,
  discussionTab,
  moveTab,
} from "./src/sections.ts";

test("historical snapshots never borrow tabs from a newer revision", () => {
  const original = {
    a: { id: "a", title: "Methods", position: 0, description: "Old" },
  };
  const later = {
    a: { ...original.a, title: "Revised methods" },
    b: { id: "b", title: "Results", position: 1, description: "" },
  };
  assert.equal(visibleTab("section:b", original), "Paper");
  assert.equal(visibleTab("section:b", later), "section:b");
  assert.deepEqual(orderedTabs(), []);
  assert.equal(orderedTabs(original)[0].title, "Methods");
  assert.equal(visibleTab("History", original), "History");
});

test("reordering tabs does not mutate the displayed revision and ties are deterministic", () => {
  const tabs = orderedTabs({
    b: { id: "b", position: 0 },
    a: { id: "a", position: 0 },
  });
  assert.deepEqual(
    tabs.map((t) => t.id),
    ["a", "b"],
  );
  assert.deepEqual(moveTab(tabs, "b", -1), ["b", "a"]);
  assert.deepEqual(moveTab(tabs, "a", -1), ["a", "b"]);
  assert.deepEqual(moveTab(tabs, "missing", 1), ["a", "b"]);
  assert.deepEqual(
    tabs.map((t) => t.id),
    ["a", "b"],
  );
});

test("each discussion routes to its own tab without changing its original target", () => {
  for (const name of [
    "Paper",
    "Experiments",
    "Pending",
    "History",
    "section:abc",
  ]) {
    assert.equal(discussionTab(tabTarget(name)), name);
  }
  assert.equal(discussionTab({ kind: "experiment", id: "abc" }), "Experiments");
  assert.equal(discussionTab({ kind: "task", id: "abc" }), "Pending");
});
