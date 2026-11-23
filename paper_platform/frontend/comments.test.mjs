import assert from "node:assert/strict";
import test from "node:test";
import {
  commentAuthor,
  recipientLabel,
  recipientCommand,
} from "./src/comments.ts";

test("comment usernames remain distinct from display names, including agent owners", () => {
  assert.equal(
    commentAuthor({ kind: "human", label: "Alice Profile", username: "alice" }),
    "alice",
  );
  assert.equal(
    commentAuthor({
      kind: "agent",
      label: "Reviewer (Alice Profile)",
      name: "Reviewer",
      owner_username: "alice",
    }),
    "Reviewer (alice)",
  );
});

test("legacy comments preserve their recorded names and default to General", () => {
  const old = { kind: "human", label: "Former display name" };
  assert.equal(commentAuthor(old), "Former display name");
  assert.equal(
    commentAuthor({ kind: "agent", label: "Old bot (Former owner)" }),
    "Old bot (Former owner)",
  );
  assert.equal(recipientLabel(), "General");
  assert.deepEqual(old, { kind: "human", label: "Former display name" });
});

test("recipient choices use stable IDs and never substitute General for a missing user", () => {
  const people = [
    { kind: "user", id: "human:2", label: "bob" },
    { kind: "agent", id: "agent:uuid", label: "Review (bob)" },
  ];
  assert.deepEqual(recipientCommand("general", people), { kind: "general" });
  assert.deepEqual(recipientCommand("human:2", people), {
    kind: "user",
    id: "human:2",
  });
  assert.deepEqual(recipientCommand("agent:uuid", people), {
    kind: "agent",
    id: "agent:uuid",
  });
  assert.throws(
    () => recipientCommand("human:3", people),
    /available recipient/,
  );
  assert.equal(recipientLabel(people[1]), "Review (bob)");
});
