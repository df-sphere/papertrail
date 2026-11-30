type ReviewState = {
  branch: string;
  merge_source_branch?: string;
  status: string;
  stale: boolean;
  remaining: number;
  can_approve: boolean;
  historical?: boolean;
};

// Explain the next permitted step, including when validation succeeded but the
// current reader cannot publish. Server permissions remain authoritative.
export function reviewFeedback(row: ReviewState) {
  if (row.historical || !["draft", "ready", "changes_requested"].includes(row.status)) return null;
  const merge = !!row.merge_source_branch;
  const owner = row.branch === "master" ? "root" : "the destination branch owner";
  if (row.stale) return {
    title: "The comparison needs updating",
    detail: "A branch has changed. Refresh the comparison, review the new changes, then validate again.",
    waiting: false,
  };
  if (row.remaining) return {
    title: `${row.remaining} unresolved ${row.remaining === 1 ? "conflict" : "conflicts"}`,
    detail: "Resolve each conflict, then validate the combined paper and experiments.",
    waiting: false,
  };
  if (row.status === "ready") return row.can_approve ? {
    title: `Validation passed — ready to ${merge ? "merge" : "commit"}`,
    detail: `Next: enter a commit message, confirm that you reviewed this revision, then click ${merge ? "Approve and merge" : "Approve and commit"}. Validation has not changed the branch.`,
    waiting: false,
  } : {
    title: `Validation passed — awaiting ${row.branch === "master" ? "root" : "branch owner"} approval`,
    detail: `The ${merge ? "merge" : "commit"} has not happened yet. Share this review link with ${owner}. They can also open it from Staging to review and approve it.`,
    waiting: true,
  };
  return {
    title: "Next: validate for review",
    detail: `Validation checks the combined paper and experiments without changing the branch. ${row.can_approve ? `After it passes, you can approve and ${merge ? "merge" : "commit"} here.` : `Final approval must come from ${owner}.`}`,
    waiting: false,
  };
}
