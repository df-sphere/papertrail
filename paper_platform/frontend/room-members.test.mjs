import test from "node:test";
import assert from "node:assert/strict";
import {
  roomRemovalTargets,
  filterRoomRemovalTargets,
  selectedRoomRemovalTarget,
} from "./src/roomMembers.ts";

const people = [
  { id: "1", username: "alice", can_remove: true },
  { id: "2", username: "professor", can_remove: false },
];
const agents = [
  { id: "1", label: "sqr_chat (alice)", can_remove: true },
  { id: "3", label: "Restricted agent", can_remove: false },
];

test("only permitted people and agents can be selected, with distinct identities", () => {
  const targets = roomRemovalTargets(people, agents, "alice");
  assert.deepEqual(
    targets.map((t) => t.key),
    ["user:1", "agent:1"],
  );
  assert.deepEqual(selectedRoomRemovalTarget(targets, "user:1").payload, {
    user_id: "1",
  });
  assert.deepEqual(selectedRoomRemovalTarget(targets, "agent:1").payload, {
    agent_id: "1",
  });
  assert.equal(targets[0].self, true);
});
test("the last person cannot leave, but their agent can still be removed", () => {
  const targets = roomRemovalTargets(people.slice(0, 1), agents, "alice");
  assert.match(targets[0].blocked, /last person/);
  assert.equal(selectedRoomRemovalTarget(targets, "user:1"), undefined);
  assert.ok(selectedRoomRemovalTarget(targets, "agent:1"));
});
test("empty, stale and forbidden selections never fall back to another member", () => {
  const targets = roomRemovalTargets(people, agents, "alice");
  for (const key of ["", "user:2", "agent:3", "user:missing"])
    assert.equal(selectedRoomRemovalTarget(targets, key), undefined);
  assert.equal(selectedRoomRemovalTarget([], "user:1"), undefined);
});
test("search matches usernames and agent owners without changing the target identity", () => {
  const targets = roomRemovalTargets(people, agents, "alice");
  assert.equal(filterRoomRemovalTargets(targets, " ALICE ").length, 2);
  assert.deepEqual(filterRoomRemovalTargets(targets, "SQR"), [targets[1]]);
  assert.deepEqual(filterRoomRemovalTargets(targets, "missing"), []);
});
