import test from "node:test";
import assert from "node:assert/strict";
import {
  orderedTabs,
  visibleTab,
  tabTarget,
  discussionTab,
  moveTab,
  sectionExperiments,
  unassignedExperiments,
  paperDestination,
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

test("removed sections leave navigation while their experiments remain discoverable", () => {
  const active = { id: "a", title: "Methods", position: 0 };
  const removed = { id: "b", title: "Results", position: 1, removed: true };
  const experiments = [
    { id: "one", tab_ids: ["a", "b"] },
    { id: "two", tab_ids: ["b"] },
    { id: "three", tab_ids: [] },
    { id: "deleted", tab_ids: [], deleted: true },
  ];
  assert.deepEqual(orderedTabs({ a: active, b: removed }), [active]);
  assert.deepEqual(
    sectionExperiments(experiments, "b").map((e) => e.id),
    ["one", "two"],
  );
  assert.deepEqual(
    unassignedExperiments(experiments, [active, removed]).map((e) => e.id),
    ["two", "three"],
  );
  assert.equal(visibleTab("section:b", { b: removed }), "section:b");
  assert.deepEqual(experiments[0].tab_ids, ["a", "b"]);
});

test("paper links use the selected revision when current and the retained destination when stale", () => {
  const tab = {
    id: "a",
    paper_link: {
      page: 3,
      manuscript_sha256: "original",
      commit_id: "starting",
    },
  };
  assert.deepEqual(paperDestination(tab, "selected", "original"), {
    page: 3,
    commit: "selected",
    stale: false,
  });
  assert.deepEqual(paperDestination(tab, "selected", "new"), {
    page: 3,
    commit: "starting",
    stale: true,
  });
  assert.deepEqual(paperDestination(tab, "selected"), {
    page: 3,
    commit: "starting",
    stale: true,
  });
  assert.equal(
    paperDestination({ id: "unlinked" }, "selected", "original"),
    null,
  );
});
