import assert from "node:assert/strict";
import { resolve } from "node:path";

export async function commentBrowserChecks({
  page,
  api,
  rootApi,
  pid,
  output,
  check,
}) {
  const branch = "demo/charts";
  const head = async () => ({...(await api(`papers/${pid}/?branch=demo%2Fcharts`)), discussion:await api(`papers/${pid}/discussions/?branch=demo%2Fcharts`)});
  const people = await api(`papers/${pid}/participants/`);
  const alice = people.find((p) => p.username === "alice"),
    root = people.find((p) => p.username === "root");
  const agent = await api("agents/", "POST", {
    name: "Comment reviewer",
    paper_ids: [pid],
  });
  const agentId = `agent:${agent.id}`;
  const experiment = Object.values((await head()).state.experiments).find(
    (ex) => ex.title === "Two charts and an editable table",
  );
  const card = () => page.locator(`[data-experiment-id="${experiment.id}"]`);
  async function open() {
    await page.getByLabel("Selected paper").selectOption(pid);
    await page.getByLabel("Workspace branch").selectOption(branch);
    await page
      .getByRole("navigation")
      .getByRole("button", { name: "Experiments", exact: true })
      .click();
    await card().getByRole("button", { name: "Discuss", exact: true }).click();
    await card().getByLabel("To", { exact: true }).waitFor();
  }
  async function post(body, recipient = "general") {
    await card().locator("textarea").fill(body);
    await card().getByLabel("To", { exact: true }).selectOption(recipient);
    await card()
      .getByRole("button", { name: "Post comment", exact: true })
      .click();
    await card().locator(".comment").getByText(body, { exact: true }).waitFor();
    return head();
  }
  const find = (record, body) =>
    Object.values(record.discussion.threads)
      .flatMap((t) => t.comments)
      .find((c) => c.body === body);
  let original, directed;
  await open();
  await check(
    "General experiment comment retains username without advancing the content commit",
    async () => {
      const before = await head();
      assert.equal(
        await card().getByLabel("To", { exact: true }).inputValue(),
        "general",
      );
      original = await post("General experiment review");
      assert.equal(original.id, before.id);
      assert.equal(original.sequence, before.sequence);
      for (const field of [
        "title",
        "manuscript",
        "experiments",
        "artifacts",
        "tabs",
      ])
        assert.deepEqual(original.state[field], before.state[field]);
      assert.equal(
        find(original, "General experiment review").actor.username,
        "alice",
      );
      assert.equal(
        find(original, "General experiment review").recipient.kind,
        "general",
      );
      const comment = card()
        .locator(".comment")
        .filter({ hasText: "General experiment review" });
      assert.equal(
        await comment.locator(".author strong").textContent(),
        "alice",
      );
      assert.equal(
        await comment.locator(".comment-recipient").textContent(),
        "→ General",
      );
    },
  );
  await check(
    "user and agent recipients are shown on comments and replies and remain visible to other participants",
    async () => {
      await card()
        .locator(".thread")
        .filter({ hasText: "General experiment review" })
        .getByRole("button", { name: "Reply", exact: true })
        .click();
      await post("Root please review", root.id);
      directed = await post("Agent please inspect the table", agentId);
      assert.equal(
        find(directed, "Root please review").recipient.username,
        "root",
      );
      assert.equal(
        find(directed, "Agent please inspect the table").recipient.label,
        "Comment reviewer (alice)",
      );
      const thread = Object.values(directed.discussion.threads).find((t) =>
        t.comments.some((c) => c.body === "Agent please inspect the table"),
      );
      const response = await page.request.post(
        new URL(`/api/papers/${pid}/changes/`, page.url()).href,
        {
          headers: {
            Authorization: `Bearer ${agent.token}`,
            "Idempotency-Key": crypto.randomUUID(),
          },
          data: {
            branch,
            expected_head: directed.id,
            note: "Agent review",
            command: {
              type: "comment",
              thread_id: thread.id,
              body: "Agent review response",
              recipient: { kind: "user", id: alice.id },
            },
          },
        },
      );
      assert.equal(response.status(), 200);
      directed = await head();
      const otherUser = await rootApi(`papers/${pid}/discussions/?branch=demo%2Fcharts`);
      assert.deepEqual(otherUser.threads, directed.discussion.threads);
      await page.reload();
      await open();
      const reply = card()
        .locator(".comment")
        .filter({ hasText: "Agent review response" });
      assert.equal(
        await reply.locator(".author strong").textContent(),
        "Comment reviewer (alice)",
      );
      assert.equal(
        await reply.locator(".comment-recipient").textContent(),
        "→ alice",
      );
      await card().screenshot({
        path: resolve(output, "comments-desktop.png"),
      });
    },
  );
  await check(
    "earlier browser revision restores its table with live commit-linked discussion",
    async () => {
      const changed = structuredClone(
        directed.state.experiments[experiment.id],
      );
      changed.summary = "Later experiment result";
      changed.evidence.subsections[1].tables[0].rows[0][1] = "9.99";
      await api(`papers/${pid}/changes/`, "POST", {
        branch,
        expected_head: directed.id,
        note: "Later evidence",
        command: { type: "experiment", ...changed },
      });
      await page.reload();
      await open();
      await card()
        .getByText("Later experiment result", { exact: true })
        .waitFor();
      await page.getByLabel("Workspace revision").selectOption(original.id);
      await card()
        .getByRole("button", { name: "Discuss", exact: true })
        .click();
      await card()
        .locator(".comment")
        .getByText("General experiment review", { exact: true })
        .waitFor();
      assert.equal(
        await card()
          .getByText("Agent review response", { exact: true })
          .count(),
        1,
      );
      assert.equal(await card().getByText("9.99", { exact: true }).count(), 0);
      assert.equal(
        await card()
          .getByRole("button", { name: "Post comment", exact: true })
          .count(),
        1,
      );
      await page.getByLabel("Workspace revision").selectOption("");
      await card()
        .getByRole("button", { name: "Discuss", exact: true })
        .click();
      await card().getByLabel("To", { exact: true }).waitFor();
    },
  );
  await check(
    "unavailable recipient preserves the draft without a partial commit and General retry works on mobile",
    async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await card().locator("textarea").fill("Keep this unsent review");
      await card().getByLabel("To", { exact: true }).selectOption(agentId);
      await api(`agents/${agent.id}/revoke/`, "POST", {});
      const before = await head();
      await card()
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .getByRole("alert")
        .filter({ hasText: /Recipient is no longer available/ })
        .waitFor();
      assert.equal(
        await card().locator("textarea").inputValue(),
        "Keep this unsent review",
      );
      assert.equal((await head()).id, before.id);
      await post("Keep this unsent review");
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      await card().screenshot({ path: resolve(output, "comments-mobile.png") });
    },
  );
}
