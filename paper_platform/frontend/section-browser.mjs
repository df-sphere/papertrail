import assert from "node:assert/strict";
import { resolve } from "node:path";

export async function sectionBrowserChecks({
  page,
  api,
  rootApi,
  pid,
  output,
  check,
}) {
  const branch = "draft/section-snapshots";
  const master = await rootApi(`papers/${pid}/`);
  await api(`papers/${pid}/branches/`, "POST", {
    name: branch,
    from_branch: "master",
    base_commit: master.id,
    expected_head: master.id,
    note: "Exercise complete section snapshots",
  });
  async function head(name = branch) {
    return api(`papers/${pid}/?branch=${encodeURIComponent(name)}`);
  }
  async function publish(command, name = branch) {
    const base = await head(name);
    return api(
      `papers/${pid}/changes/`,
      "POST",
      {
        branch: name,
        expected_head: base.id,
        command,
        note: "Section browser verification",
      },
      crypto.randomUUID(),
    );
  }
  async function refresh() {
    await page
      .getByRole("button", { name: "Refresh workspace", exact: true })
      .click();
    await page.waitForFunction(
      () =>
        !document.querySelector('button[aria-label="Refresh workspace"]')
          ?.disabled,
    );
  }
  async function chooseTab(name) {
    await page
      .getByRole("navigation")
      .getByRole("button", {
        name: name === "Pending" ? /^Pending/ : name,
        exact: name !== "Pending",
      })
      .click();
  }
  async function post(body) {
    await page.getByLabel("Add a review note", { exact: true }).fill(body);
    await page
      .getByRole("button", { name: "Post comment", exact: true })
      .click();
    await page.locator(".comment").getByText(body, { exact: true }).waitFor();
  }
  await page.getByLabel("Selected paper").selectOption(pid);
  await refresh();
  await page.getByLabel("Workspace branch").selectOption(branch);
  await page.getByRole("button", { name: "Add tab", exact: true }).waitFor();

  let methods, results, experimentId, snapshot, tabThread;
  await check(
    "custom tabs and experiment evidence are committed and shared between sections",
    async () => {
      for (const title of ["Methods section", "Results section"]) {
        await page
          .getByRole("button", { name: "Add tab", exact: true })
          .click();
        const dialog = page.getByRole("dialog", {
          name: "Add tab",
          exact: true,
        });
        await dialog.getByLabel("Tab title", { exact: true }).fill(title);
        await dialog
          .getByLabel("Section description")
          .fill("Evidence for " + title);
        await dialog
          .getByRole("button", { name: "Save tab", exact: true })
          .click();
        await dialog.waitFor({ state: "detached" });
      }
      const state = (await head()).state;
      methods = Object.values(state.tabs).find(
        (t) => t.title === "Methods section",
      ).id;
      results = Object.values(state.tabs).find(
        (t) => t.title === "Results section",
      ).id;
      await chooseTab("Results section");
      await page
        .getByRole("button", { name: "Move tab up", exact: true })
        .click();
      await page.waitForFunction(
        () =>
          document.querySelector('button[aria-label="Move tab up"]')
            ?.disabled === true &&
          document.querySelector('button[aria-label="Refresh workspace"]')
            ?.disabled === false,
      );
      assert.equal((await head()).state.tabs[results].position, 0);
      await page
        .getByRole("button", { name: "Add experiment", exact: true })
        .click();
      const dialog = page.getByRole("dialog", {
        name: "Add experiment",
        exact: true,
      });
      await dialog
        .getByLabel("Title", { exact: true })
        .fill("Reproducible section experiment");
      await dialog
        .getByLabel("Research question or narrative evidence")
        .fill("Does the control agree?");
      await dialog
        .getByLabel("Summary", { exact: true })
        .fill("Original measured result");
      await dialog
        .getByLabel("Conclusions", { exact: true })
        .fill("Original limited conclusion");
      await dialog
        .getByRole("checkbox", { name: "Methods section", exact: true })
        .check();
      assert.equal(
        await dialog
          .getByRole("checkbox", { name: "Results section", exact: true })
          .isChecked(),
        true,
      );
      await dialog.getByLabel("Optional structured measurements (JSON)").fill(
        JSON.stringify([
          {
            name: "Score",
            unit: "ratio",
            reference: "control",
            group: "A",
            aggregation: "mean",
            run_id: "section-1",
            value: 0.8,
          },
          {
            name: "Score",
            unit: "ratio",
            reference: "control",
            group: "B",
            aggregation: "mean",
            run_id: "section-2",
            value: null,
          },
        ]),
      );
      await dialog
        .getByRole("button", { name: "Add supporting script", exact: true })
        .click();
      await dialog
        .getByLabel("Script filename 1", { exact: true })
        .fill("analysis.py");
      await dialog
        .getByLabel("Script content 1", { exact: true })
        .fill('print("retained evidence")\n');
      await dialog
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      const record = await head();
      const ex = Object.values(record.state.experiments).find(
        (ex) => ex.title === "Reproducible section experiment",
      );
      experimentId = ex.id;
      assert.ok(ex.number > 0);
      assert.deepEqual(new Set(ex.tab_ids), new Set([methods, results]));
      await page
        .getByRole("cell", { name: "0.8 ratio", exact: true })
        .waitFor();
      await page
        .getByRole("cell", { name: "Missing ratio", exact: true })
        .waitFor();
      await chooseTab("Methods section");
      await page
        .getByRole("heading", { name: ex.title, exact: true })
        .waitFor();
      await page
        .locator("summary")
        .getByText("analysis.py", { exact: true })
        .click();
      await page
        .locator("pre")
        .getByText('print("retained evidence")', { exact: true })
        .waitFor();
    },
  );

  await check(
    "comments on custom and built-in tabs create attributed commits",
    async () => {
      let before = await head();
      await post("Please address the methods assumptions");
      let after = await head();
      assert.equal(after.parent, before.id);
      tabThread = Object.values(after.state.threads).find(
        (t) => t.comments[0].body === "Please address the methods assumptions",
      ).id;
      assert.deepEqual(after.state.threads[tabThread].target, {
        kind: "tab",
        id: methods,
      });
      await publish({
        type: "comment",
        thread_id: tabThread,
        body: "Agent checked the original assumptions",
      });
      await refresh();
      await page
        .locator(".comment")
        .getByText("Agent checked the original assumptions", { exact: true })
        .waitFor();
      for (const name of ["Experiments", "Pending", "History"]) {
        await chooseTab(name);
        before = await head();
        await post(`A request in ${name}`);
        after = await head();
        assert.equal(after.parent, before.id);
        const thread = Object.values(after.state.threads).find(
          (t) => t.comments[0].body === `A request in ${name}`,
        );
        assert.deepEqual(thread.target, {
          kind: "tab",
          id: name.toLowerCase(),
        });
        assert.equal(thread.comments[0].actor.kind, "human");
      }
      snapshot = await head();
      await chooseTab("Pending");
      await page
        .locator(".pending-thread")
        .filter({ hasText: "Please address the methods assumptions" })
        .click();
      await page
        .getByRole("heading", { name: "Methods section", exact: true })
        .waitFor();
    },
  );

  await check(
    "later edits and discussion resolution do not rewrite older revisions",
    async () => {
      await page.getByRole("button", { name: "Edit tab", exact: true }).click();
      let dialog = page.getByRole("dialog", { name: "Edit tab", exact: true });
      await dialog
        .getByLabel("Tab title", { exact: true })
        .fill("Revised methods");
      await dialog
        .getByLabel("Section description")
        .fill("Later section explanation");
      await dialog
        .getByRole("button", { name: "Save tab", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      await page
        .getByRole("button", { name: "Edit experiment", exact: true })
        .click();
      dialog = page.getByRole("dialog", {
        name: "Edit experiment",
        exact: true,
      });
      await dialog
        .getByLabel("Summary", { exact: true })
        .fill("Later measured result");
      await dialog
        .getByLabel("Conclusions", { exact: true })
        .fill("Later conclusion");
      await dialog
        .getByLabel("Script content 1", { exact: true })
        .fill('print("later evidence")\n');
      await dialog
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await dialog.waitFor({ state: "detached" });
      await page.getByRole("button", { name: "Resolve", exact: true }).click();
      await page.getByRole("button", { name: "Reopen", exact: true }).waitFor();
      await publish({
        type: "comment",
        thread_id: tabThread,
        body: "Later reply that old commits must not show",
      });
      const before = await head();
      await api(
        `papers/${pid}/edit/`,
        "POST",
        {
          branch,
          expected_head: before.id,
          note: "Later manuscript in the same workspace",
          document: {
            format: "latex",
            title: "Later section manuscript",
            body: "\\documentclass{article}\n\\begin{document}\nLater section manuscript.\n\\end{document}",
          },
        },
        crypto.randomUUID(),
      );
      await refresh();
      await page.getByLabel("Workspace revision").selectOption(snapshot.id);
      await page
        .getByRole("heading", { name: snapshot.state.title, exact: true })
        .waitFor();
      await page
        .getByRole("heading", { name: "Methods section", exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("navigation")
          .getByRole("button", { name: "Revised methods", exact: true })
          .count(),
        0,
      );
      await page
        .getByText("Original measured result", { exact: true })
        .waitFor();
      await page
        .getByText("Original limited conclusion", { exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByText("Later reply that old commits must not show", {
            exact: true,
          })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "Post comment", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByRole("button", { name: "Edit experiment", exact: true })
          .count(),
        0,
      );
      await page
        .locator(".thread-status")
        .getByText("Open discussion", { exact: true })
        .waitFor();
      await page
        .locator("summary")
        .getByText("analysis.py", { exact: true })
        .click();
      await page
        .locator("pre")
        .getByText('print("retained evidence")', { exact: true })
        .waitFor();
      await chooseTab("Paper");
      assert.ok(
        (
          await page
            .getByRole("link", { name: "Download manuscript", exact: true })
            .getAttribute("href")
        ).includes(snapshot.state.manuscript.sha256),
      );
      for (const name of ["Experiments", "Pending", "History"]) {
        await chooseTab(name);
        await page
          .locator(".tab-discussion .comment")
          .getByText(`A request in ${name}`, { exact: true })
          .waitFor();
        assert.equal(
          await page
            .getByRole("button", { name: "Post comment", exact: true })
            .count(),
          0,
        );
      }
    },
  );

  await check(
    "forking an old revision restores its tabs, comments and paper together",
    async () => {
      await page
        .getByRole("button", { name: "Branch from this revision", exact: true })
        .click();
      await page.getByLabel("New branch name").fill("draft/restored-sections");
      await page
        .getByLabel("Branch purpose")
        .fill("Continue from the original evidence");
      await page
        .getByRole("button", { name: "Save to workspace", exact: true })
        .click();
      await page.waitForFunction(
        () =>
          document.querySelector('select[aria-label="Workspace branch"]')
            ?.value === "draft/restored-sections",
      );
      await page
        .getByRole("button", { name: "Add tab", exact: true })
        .waitFor();
      const restored = await head("draft/restored-sections");
      assert.deepEqual(restored.state, snapshot.state);
      await chooseTab("Methods section");
      await post("Only the restored branch receives this comment");
      assert.equal(
        Object.values((await head()).state.threads).some((t) =>
          t.comments.some(
            (c) => c.body === "Only the restored branch receives this comment",
          ),
        ),
        false,
      );
      await page.getByLabel("Workspace branch").selectOption("master");
      await page
        .getByRole("heading", { name: master.state.title, exact: true })
        .waitFor();
      assert.equal(
        await page
          .getByRole("navigation")
          .getByRole("button", { name: "Methods section", exact: true })
          .count(),
        0,
      );
      assert.equal(
        await page
          .getByText("Only the restored branch receives this comment", {
            exact: true,
          })
          .count(),
        0,
      );
    },
  );

  await check(
    "stale section comments retain their draft and retry as one commit",
    async () => {
      await page.getByLabel("Workspace branch").selectOption(branch);
      await page
        .getByRole("navigation")
        .getByRole("button", { name: "Revised methods", exact: true })
        .waitFor();
      await chooseTab("Revised methods");
      await page
        .getByLabel("Add a review note", { exact: true })
        .fill("A retained section draft");
      await publish({
        type: "comment",
        target: { kind: "tab", id: methods },
        body: "Concurrent agent section comment",
      });
      await publish({
        type: "metadata",
        title: (await head()).state.title,
        description: "Concurrent content edit while reviewing",
      });
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .getByRole("alert")
        .filter({ hasText: "The paper changed" })
        .waitFor();
      assert.equal(
        await page
          .getByLabel("Add a review note", { exact: true })
          .inputValue(),
        "A retained section draft",
      );
      await page
        .getByRole("button", { name: "Refresh snapshot", exact: true })
        .click();
      await page
        .locator(".comment")
        .getByText("Concurrent agent section comment", { exact: true })
        .waitFor();
      await page
        .getByRole("button", { name: "Post comment", exact: true })
        .click();
      await page
        .locator(".comment")
        .getByText("A retained section draft", { exact: true })
        .waitFor();
      const threads = Object.values((await head()).state.threads);
      assert.equal(
        threads
          .flatMap((t) => t.comments)
          .filter((c) => c.body === "A retained section draft").length,
        1,
      );
    },
  );

  await check(
    "section evidence and discussions remain readable on desktop and mobile",
    async () => {
      await page
        .locator(".experiment")
        .getByRole("button", { name: "Discuss", exact: true })
        .click();
      await post("A discussion on the experiment itself");
      const current = await head();
      const thread = Object.values(current.state.threads).find(
        (t) => t.comments[0].body === "A discussion on the experiment itself",
      );
      assert.deepEqual(thread.target, { kind: "experiment", id: experimentId });
      await page
        .locator("summary")
        .getByText("analysis.py", { exact: true })
        .click();
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: resolve(output, "section-tabs-desktop.png"),
        fullPage: true,
      });
      await page.setViewportSize({ width: 390, height: 844 });
      await page.screenshot({
        path: resolve(output, "section-tabs-mobile.png"),
        fullPage: true,
      });
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth + 2,
        ),
      );
      await page.setViewportSize({ width: 1500, height: 1100 });
    },
  );
}
