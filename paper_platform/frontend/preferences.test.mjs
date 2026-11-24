import assert from "node:assert/strict";
import test from "node:test";
import { readPreferences, writePreference } from "./src/preferences.ts";

function storage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    values,
  };
}

test("comments and continuous compilation persist independently and can both be disabled", () => {
  const local = storage();
  assert.deepEqual(readPreferences("alice", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: false,
    autoCompile: false,
  });
  assert.ok(writePreference("alice", "alwaysShowComments", true, local));
  assert.ok(writePreference("alice", "autoCompile", true, local));
  assert.deepEqual(readPreferences("alice", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: true,
    autoCompile: true,
  });
  assert.ok(writePreference("alice", "alwaysShowComments", false, local));
  assert.deepEqual(readPreferences("alice", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: false,
    autoCompile: true,
  });
  assert.ok(writePreference("alice", "autoCompile", false, local));
  assert.deepEqual(readPreferences("alice", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: false,
    autoCompile: false,
  });
});

test("preferences belong to a username and anonymous loading cannot overwrite them", () => {
  const local = storage();
  writePreference("alice", "alwaysShowComments", true, local);
  writePreference("bob", "autoCompile", true, local);
  assert.deepEqual(readPreferences("alice", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: true,
    autoCompile: false,
  });
  assert.deepEqual(readPreferences("bob", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: false,
    autoCompile: true,
  });
  assert.equal(writePreference("", "autoCompile", true, local), false);
  assert.deepEqual(readPreferences("", local), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: false,
    autoCompile: false,
  });
  assert.equal(local.values.size, 2);
});

test("malformed or unavailable browser storage never enables preferences or crashes", () => {
  for (const text of [
    "broken",
    "null",
    "[]",
    '{"autoCompile":"true","alwaysShowComments":1}',
    '{"darkMode":"true","originalPaperColors":1}',
  ]) {
    assert.deepEqual(readPreferences("alice", { getItem: () => text }), {
      darkMode: false,
      originalPaperColors: false,
      alwaysShowComments: false,
      autoCompile: false,
    });
  }
  const blocked = {
    getItem() {
      throw Error("blocked");
    },
    setItem() {
      throw Error("blocked");
    },
  };
  assert.deepEqual(readPreferences("alice", blocked), {
    darkMode: false,
    originalPaperColors: false,
    alwaysShowComments: false,
    autoCompile: false,
  });
  assert.equal(writePreference("alice", "autoCompile", true, blocked), false);
  assert.equal(writePreference("alice", "autoCompile", true, null), false);
});

test("theme and paper colors survive later logins and remain independent for each user", () => {
  const local = storage();
  writePreference("alice", "autoCompile", true, local);
  writePreference("alice", "darkMode", true, local);
  writePreference("alice", "originalPaperColors", true, local);
  assert.equal(readPreferences("", local).darkMode, false);
  assert.equal(readPreferences("bob", local).darkMode, false);
  assert.deepEqual(readPreferences("alice", local), {
    alwaysShowComments: false,
    autoCompile: true,
    darkMode: true,
    originalPaperColors: true,
  });
  writePreference("alice", "darkMode", false, local);
  assert.equal(readPreferences("alice", local).darkMode, false);
  assert.equal(readPreferences("alice", local).originalPaperColors, true);
  assert.equal(readPreferences("alice", local).autoCompile, true);
  assert.equal(writePreference("alice", "darkMode", true, null), false);
});

test("existing saved preferences migrate without losing comment and compilation choices", () => {
  const local = storage();
  local.setItem(
    "papertrail:preferences:v1:alice",
    JSON.stringify({ alwaysShowComments: true, autoCompile: true }),
  );
  assert.equal(readPreferences("alice", local).darkMode, false);
  writePreference("alice", "darkMode", true, local);
  assert.deepEqual(readPreferences("alice", local), {
    alwaysShowComments: true,
    autoCompile: true,
    darkMode: true,
    originalPaperColors: false,
  });
});
