import assert from "node:assert/strict";
import { resolve } from "node:path";

export async function generalPendingChecks({
  page,
  nav,
  api,
  browser,
  context,
  base,
  fixture,
  pid,
  room,
  before,
  output,
  check,
  until,
  errors,
}) {
  const title = "Everyone: review shared assumptions.";
  const pendingCard = (ui) =>
    ui.locator(".action-item").filter({ hasText: title });
  const filtered = (request) =>
    request
      .get(base + `/api/papers/${pid}/pending/?kind=general_comment`)
      .then((r) => r.json());
  let colleague, otherPage, sharedThread;
  try {
    await check(
      "General filter shows shared requests to both author and another participant",
      async () => {
        await nav("General").click();
        await page
          .getByLabel("Start a conversation", { exact: true })
          .fill(title);
        await page.getByLabel("Conversation recipient").selectOption("general");
        await page
          .getByRole("button", { name: "Post message", exact: true })
          .click();
        await page
          .locator(".room-message")
          .getByText(title, { exact: true })
          .waitFor();
        sharedThread = (
          await api(`papers/${pid}/rooms/${room.id}/threads/`)
        ).items.find((t) => t.comments[0].body === title);
        await nav("Pending").click();
        await page.getByLabel("Action type").selectOption("general_comment");
        await pendingCard(page).waitFor();
        assert.equal(
          await page
            .locator(".action-item")
            .filter({ hasText: "Please review this exact paper." })
            .count(),
          0,
        );
        assert.equal(
          await page
            .locator(".action-item")
            .filter({ hasText: "Review appendix" })
            .count(),
          0,
        );
        const mine = await filtered(context.request);
        assert.ok(mine.items.every((i) => i.kind === "comment" && i.general));
        assert.equal(
          mine.pending_count,
          Object.entries(mine.counts)
            .filter(([key]) => !["general_comment", "tagged_comment"].includes(key))
            .reduce((n, [, value]) => n + value, 0),
        );
        colleague = await browser.newContext({
          viewport: { width: 1440, height: 1050 },
        });
        const csrf = (
          await (await colleague.request.get(base + "/api/session/")).json()
        ).csrf;
        assert.equal(
          (
            await colleague.request.post(base + "/api/login/", {
              headers: { "X-CSRFToken": csrf },
              data: { username: "professor", password: fixture.professor },
            })
          ).status(),
          200,
        );
        otherPage = await colleague.newPage();
        otherPage.on("pageerror", (e) => errors.push(e.message));
        await otherPage.goto(base);
        await otherPage.locator("#paper-switch").selectOption(pid);
        await otherPage
          .locator(".sidebar nav")
          .getByRole("button", { name: /^Pending/ })
          .click();
        await otherPage
          .getByLabel("Action type")
          .selectOption("general_comment");
        await pendingCard(otherPage).waitFor();
        const theirs = await filtered(colleague.request);
        assert.deepEqual(
          theirs.items.map((i) => i.id).sort(),
          mine.items.map((i) => i.id).sort(),
        );
        await page.screenshot({
          path: resolve(output, "pending-general-comments.png"),
          fullPage: true,
        });
      },
    );
    await check(
      "resolving General removes it for everyone and reopening restores it",
      async () => {
        await pendingCard(otherPage)
          .getByRole("button", { name: "Open discussion" })
          .click();
        const conversation = otherPage
          .locator(".room-thread")
          .filter({ hasText: title });
        await conversation
          .getByRole("button", { name: "Resolve", exact: true })
          .click();
        await conversation
          .getByRole("button", { name: "Expand conversation", exact: true })
          .waitFor();
        await page
          .getByRole("button", { name: "Refresh Pending", exact: true })
          .click();
        await until(async () => (await pendingCard(page).count()) === 0);
        for (const request of [context.request, colleague.request])
          assert.ok(
            !(await filtered(request)).items.some(
              (i) => i.thread_id === sharedThread.id,
            ),
          );
        await conversation
          .getByRole("button", { name: "Expand conversation", exact: true })
          .click();
        await conversation
          .getByRole("button", { name: "Reopen", exact: true })
          .click();
        await conversation
          .getByRole("button", { name: "Resolve", exact: true })
          .waitFor();
        await page
          .getByRole("button", { name: "Refresh Pending", exact: true })
          .click();
        await pendingCard(page).waitFor();
        for (const request of [context.request, colleague.request])
          assert.ok(
            (await filtered(request)).items.some(
              (i) => i.thread_id === sharedThread.id,
            ),
          );
        assert.deepEqual(
          (await api(`papers/${pid}/branches/`)).map((b) => [b.name, b.head]),
          before,
        );
      },
    );
  } finally {
    await colleague?.close();
  }
}
