import assert from "node:assert/strict";
import test from "node:test";
import {
  clearLegacyPreferences,
  defaultPreferences,
  readLegacyPreferences,
} from "./src/preferences.ts";

function storage(value) {
  const values = new Map(Object.entries(value));
  return {
    getItem: (key) => values.get(key) ?? null,
    removeItem: (key) => values.delete(key),
    values,
  };
}
const aliceKey = "papertrail:preferences:v1:alice";

test("legacy comments migrate to experiment visibility and leave paper visibility independent", () => {
  const local = storage({
    [aliceKey]: JSON.stringify({ alwaysShowComments: true, autoCompile: true }),
  });
  assert.deepEqual(readLegacyPreferences("alice", local), {
    showExperimentComments: true,
    autoCompile: true,
  });
  assert.equal(defaultPreferences.showPaperComments, true);
  assert.equal(defaultPreferences.showExperimentComments, false);
  assert.ok(
    local.values.has(aliceKey),
    "Reading must retain the source until import succeeds",
  );
});

test("migration preserves explicit false and imports only recognized boolean choices", () => {
  const local = storage({
    [aliceKey]: JSON.stringify({
      alwaysShowComments: false,
      autoCompile: false,
      darkMode: true,
      originalPaperColors: true,
      user: "bob",
      password: "unrelated",
    }),
  });
  assert.deepEqual(readLegacyPreferences("alice", local), {
    showExperimentComments: false,
    autoCompile: false,
    darkMode: true,
    originalPaperColors: true,
  });
});

test("legacy import belongs to the signed-in username and cleanup leaves other accounts intact", () => {
  const bobKey = "papertrail:preferences:v1:bob";
  const local = storage({
    [aliceKey]: '{"darkMode":true}',
    [bobKey]: '{"autoCompile":true}',
  });
  assert.deepEqual(readLegacyPreferences("", local), {});
  assert.deepEqual(readLegacyPreferences("alice", local), { darkMode: true });
  assert.deepEqual(readLegacyPreferences("bob", local), { autoCompile: true });
  clearLegacyPreferences("alice", local);
  assert.equal(local.values.has(aliceKey), false);
  assert.equal(local.values.has(bobKey), true);
});

test("malformed or blocked browser storage has no preferences to import", () => {
  for (const text of [
    "broken",
    "null",
    "[]",
    '{"darkMode":"true","autoCompile":1}',
  ]) {
    assert.deepEqual(
      readLegacyPreferences("alice", { getItem: () => text }),
      {},
    );
  }
  const blocked = {
    getItem() {
      throw Error("blocked");
    },
    removeItem() {
      throw Error("blocked");
    },
  };
  assert.deepEqual(readLegacyPreferences("alice", blocked), {});
  assert.deepEqual(readLegacyPreferences("alice", null), {});
  assert.doesNotThrow(() => clearLegacyPreferences("alice", blocked));
});

test("legacy usernames use the existing encoded key and missing fields stay unset", () => {
  const local = storage({
    "papertrail:preferences:v1:a%2Bb": '{"darkMode":false}',
  });
  assert.deepEqual(readLegacyPreferences("a+b", local), { darkMode: false });
  clearLegacyPreferences("a+b", local);
  assert.equal(local.values.size, 0);
});
