import test from "node:test";
import assert from "node:assert/strict";
import {
  mayApplyRemote,
  sameDraftPayload,
  mergeMessages,
  draftText,
  statusLabel,
} from "./src/chatState.ts";

test("remote draft changes apply only while the local buffer still matches its saved base", () => {
  const saved = { document: { title: "Draft", body: "Original" } };
  assert.equal(mayApplyRemote(structuredClone(saved), saved), true);
  assert.equal(
    mayApplyRemote({ document: { title: "Draft", body: "New typing" } }, saved),
    false,
  );
});
test("history pages and live events merge without duplicates or losing old messages", () => {
  const merged = mergeMessages(
    [
      { id: 30, text: "latest" },
      { id: 20, text: "middle" },
    ],
    [
      { id: 10, text: "old" },
      { id: 30, text: "updated" },
    ],
  );
  assert.deepEqual(
    merged.map((m) => m.id),
    [10, 20, 30],
  );
  assert.equal(merged[2].text, "updated");
});
test("agent corrections ignore object key order and transient compiler feedback, but preserve edits and uploads", () => {
  const saved = {
    document: { format: "latex", title: "Paper", body: "\\textbf{Result" },
    compile_error: "",
  };
  const local = {
    compile_error: "Missing }",
    document: { body: "\\textbf{Result", title: "Paper", format: "latex" },
  };
  assert.equal(mayApplyRemote(local, saved), true);
  assert.equal(
    sameDraftPayload(local, saved),
    false,
    "compiler errors still reach the agent",
  );
  assert.equal(sameDraftPayload({ ...local, compile_error: "" }, saved), true);
  assert.equal(
    mayApplyRemote(
      { ...local, document: { ...local.document, body: "New human wording" } },
      saved,
    ),
    false,
  );
  assert.equal(
    mayApplyRemote(
      { uploads: { figure: "new" } },
      { uploads: { figure: "old" } },
    ),
    false,
  );
  assert.equal(
    mayApplyRemote(
      { fields: { tab_ids: ["a", "b"] } },
      { fields: { tab_ids: ["b", "a"] } },
    ),
    false,
  );
});
test("draft comparisons omit binary uploads and transient compilation errors", () => {
  const value = draftText({
    fields: { title: "Result" },
    uploads: { private: "BASE64" },
    compile_error: "old error",
  });
  assert.ok(value.includes("Result"));
  assert.ok(!value.includes("BASE64"));
  assert.ok(!value.includes("old error"));
});
test("status distinguishes disconnected service, ongoing work and human approval", () => {
  assert.equal(statusLabel("ready"), "Ready · waiting for messages");
  assert.equal(statusLabel("waiting_approval"), "Waiting for your approval");
  assert.equal(statusLabel("disconnected"), "Disconnected");
});
