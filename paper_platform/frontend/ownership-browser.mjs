import assert from "node:assert/strict";
import { resolve } from "node:path";

export async function ownershipBrowserChecks({
  page,
  api,
  rootApi,
  pid,
  output,
  check,
  sourceBranch = "demo/charts",
}) {
  const other = "ownership/root",
    mine = "ownership/alice";
  const source = await api(
    `papers/${pid}/?branch=${encodeURIComponent(sourceBranch)}`,
  );
  await rootApi(`papers/${pid}/branches/`, "POST", {
    name: other,
    from_branch: sourceBranch,
    base_commit: source.id,
    expected_head: source.id,
    note: "Root-owned test branch",
  });
  const head = (branch = mine) =>
    api(`papers/${pid}/?branch=${encodeURIComponent(branch)}`);
  async function chooseTab(name) {
    await page
      .getByRole("navigation")
      .getByRole("button", { name, exact: true })
      .click();
  }
  async function rootComment(body, expected) {
    return rootApi(`papers/${pid}/changes/`, "POST", {
      branch: mine,
      expected_head: expected,
      note: "Participant review during editing",
      command: { type: "comment", body },
    });
  }
  await page.reload();
  await page.getByLabel("Selected paper").selectOption(pid);
  await page.getByLabel("Workspace branch").selectOption(other);
  await check(
    "noncreator sees shared comments, creator attribution and new-branch editing",
    async () => {
      await page.getByText("Branch creator: root", { exact: true }).waitFor();
      await chooseTab("Experiments");
      assert.equal(
        await page
          .getByRole("button", { name: "Edit experiment", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "Add experiment", exact: true })
          .count(),
        0,
      );
      await chooseTab("Paper");
      await page
        .getByLabel("Add a review note", { exact: true })
        .fill("Alice can review root's branch");
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .locator(".comment")
        .getByText("Alice can review root's branch", { exact: true })
        .waitFor();
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      assert.equal(
        await editor
          .getByLabel("Save changes to", { exact: true })
          .inputValue(),
        "new",
      );
      assert.equal(
        await editor
          .getByLabel("Save changes to", { exact: true })
          .locator('option[value="existing"]')
          .isDisabled(),
        true,
      );
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();
      await page.screenshot({
        path: resolve(output, "branch-ownership.png"),
        fullPage: true,
      });
      await page
        .getByRole("button", { name: "Create your own branch", exact: true })
        .click();
      await page.getByLabel("New branch name").fill(mine);
      await page.getByLabel("Branch purpose").fill("Alice's content work");
      await page
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await page.getByText("Branch creator: alice", { exact: true }).waitFor();
      assert.equal((await head()).actor.username, "alice");
    },
  );
  await check(
    "paper save appends after participant comments and preserves experiments",
    async () => {
      const before = await head();
      await page
        .getByRole("button", { name: "Edit paper", exact: true })
        .click();
      const editor = page.getByRole("dialog", {
        name: "Edit paper",
        exact: true,
      });
      await editor
        .getByLabel("Paper title", { exact: true })
        .fill("Owner's revised manuscript");
      await editor.getByRole("button", { name: "Done", exact: true }).click();
      await editor
        .getByLabel("Commit comment", { exact: true })
        .fill("Keep the incoming review");
      const comment = await rootComment(
        "Root's comment during paper editing",
        before.id,
      );
      await editor
        .getByRole("button", { name: "Commit changes", exact: true })
        .click();
      await editor.waitFor({ state: "detached" });
      const saved = await head();
      assert.equal(saved.parent, before.id);
      assert.deepEqual((await api(`papers/${pid}/discussions/?branch=${encodeURIComponent(mine)}`)).threads, comment.discussion.threads);
      assert.deepEqual(saved.state.experiments, before.state.experiments);
      assert.equal(saved.state.title, "Owner's revised manuscript");
      await page
        .locator(".comment")
        .getByText("Root's comment during paper editing", { exact: true })
        .waitFor();
    },
  );
  await check(
    "experiment save retains intervening comments, manuscript, charts and tables",
    async () => {
      await chooseTab("Experiments");
      const before = await head();
      const ex = Object.values(before.state.experiments).find(
        (item) => item.evidence,
      );
      assert.ok(ex);
      const card = page.locator(`[data-experiment-id="${ex.id}"]`);
      await card
        .getByRole("button", { name: "Edit experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Edit experiment",
        exact: true,
      });
      await dialog
        .getByLabel("Summary", { exact: true })
        .fill("Owner saves while the review continues");
      await dialog
        .getByLabel("Commit comment", { exact: true })
        .fill("Retain all comments and evidence");
      const comment = await rootComment(
        "Root's comment during experiment editing",
        before.id,
      );
      await dialog
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      const saved = await head();
      assert.equal(saved.parent, before.id);
      assert.deepEqual((await api(`papers/${pid}/discussions/?branch=${encodeURIComponent(mine)}`)).threads, comment.discussion.threads);
      assert.deepEqual(saved.state.manuscript, before.state.manuscript);
      assert.deepEqual(saved.state.experiments[ex.id].evidence, ex.evidence);
      assert.equal(
        saved.state.experiments[ex.id].summary,
        "Owner saves while the review continues",
      );
    },
  );
}
