import { useEffect, useRef, useState } from "react";
import {
  GitBranch,
  GitMerge,
  ArrowUpRight,
  MessageSquare,
  X,
} from "lucide-react";

export type Branch = {
  name: string;
  head: string;
  sequence: number;
  review: boolean;
  creator?: {
    id: string;
    kind: string;
    label: string;
    username?: string;
    name?: string;
    owner_username?: string;
  };
  can_edit?: boolean;
  sync?: { state: string; message: string; checked_at: string | null };
};
export type Proposal = {
  id: string;
  source_branch: string;
  target_branch: string;
  source_head: string;
  target_head: string;
  base: string;
  review_head: string;
  review_branch: string;
  status: string;
  merged_commit: string | null;
  rationale: string;
  discussion: {
    id: string;
    body: string;
    actor: { label: string };
    created_at: string;
  }[];
  updated_at: string;
};
type Resolution = {
  choice: string;
  value?: unknown;
  reason: string;
  actor: { label: string };
};
type Difference = {
  id: string;
  path: string[];
  kind: string;
  root_required: boolean;
  base: unknown;
  target: unknown;
  source: unknown;
  missing: { base: boolean; target: boolean; source: boolean };
  resolution: Resolution | null;
};
type Detail = Proposal & {
  conflicts: Difference[];
  unresolved: number;
  changed_sections: string[];
};
type Request = <T>(
  path: string,
  method?: string,
  body?: unknown,
  key?: string,
) => Promise<T>;
type Props = {
  paperId: string;
  branch: string;
  branches: Branch[];
  proposals: Proposal[];
  request: Request;
  owner: boolean;
  editor: boolean;
  root: boolean;
  refresh: () => Promise<void>;
  inspect: (branch: string, commit: string) => void;
  merged: (branch: string) => void;
  requestedReview?: { id: string; request: number };
  pendingOnly?: boolean;
  openMerge?: () => void;
};
const describe = (v: unknown, missing = false) =>
  missing
    ? "Not present"
    : typeof v === "string"
      ? v
      : JSON.stringify(v, null, 2);

export function MergePanel({
  paperId,
  branch,
  branches,
  proposals,
  request,
  owner,
  editor,
  root,
  refresh,
  inspect,
  merged,
  requestedReview,
  pendingOnly = false,
  openMerge,
}: Props) {
  const [selected, setSelected] = useState(""),
    [detail, setDetail] = useState<Detail | null>(null),
    [creating, setCreating] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [confirmed, setConfirmed] = useState(false),
    [note, setNote] = useState(""),
    [message, setMessage] = useState("");
  const retry = useRef<{ signature: string; key: string } | null>(null);
  useEffect(() => {
    if (requestedReview?.id) setSelected(requestedReview.id);
  }, [requestedReview?.request]);
  const summary = proposals.find((p) => p.id === selected);
  useEffect(() => {
    let live = true;
    setConfirmed(false);
    if (!selected) {
      setDetail(null);
      return;
    }
    request<Detail>(`papers/${paperId}/merges/${selected}/`)
      .then((p) => {
        if (live) {
          setDetail(p);
          setNote(`Merge ${p.source_branch} into ${p.target_branch}`);
        }
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [selected, summary?.review_head, summary?.status, paperId]);
  async function mutate(
    action: string,
    payload: Record<string, unknown> = {},
    changeNote = note,
  ) {
    if (!detail || busy) return;
    setBusy(true);
    setError("");
    const body = {
      action,
      payload,
      note: changeNote,
      expected_review: detail.review_head,
      ...(action === "complete"
        ? {
            expected_source: detail.source_head,
            expected_target: detail.target_head,
            confirm_review: confirmed,
          }
        : {}),
    };
    const signature = JSON.stringify({ id: detail.id, body });
    if (retry.current?.signature !== signature)
      retry.current = { signature, key: crypto.randomUUID() };
    try {
      await request(
        `papers/${paperId}/merges/${detail.id}/`,
        "POST",
        body,
        retry.current.key,
      );
      retry.current = null;
      setConfirmed(false);
      setDetail(
        await request<Detail>(`papers/${paperId}/merges/${detail.id}/`),
      );
      await refresh();
      if (action === "complete") merged(detail.target_branch);
      if (action === "comment") setMessage("");
    } catch (e) {
      setError((e as Error).message);
      throw e;
    } finally {
      setBusy(false);
    }
  }
  const visible = proposals.filter(
    (p) =>
      !pendingOnly ||
      (p.target_branch === branch && ["open", "stale"].includes(p.status)),
  );
  return (
    <section className="card merge-panel">
      <div className="section-heading">
        <div>
          <h3>
            <GitMerge size={17} /> Merge reviews{" "}
            <span className="count">{visible.length}</span>
          </h3>
          <p>
            Compare both branches, preserve their discussions, and review the
            combined result.
          </p>
        </div>
        {editor && branches.filter((b) => !b.review).length > 1 && (
          <button
            onClick={() => {
              if (openMerge) {
                openMerge();
                return;
              }
              setCreating(!creating);
              setError("");
            }}
          >
            Review a merge
          </button>
        )}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {creating && (
        <form
          className="merge-create"
          onSubmit={async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const source = branches.find((b) => b.name === f.get("source")),
              target = branches.find((b) => b.name === f.get("target"));
            if (!source || !target) return;
            setBusy(true);
            setError("");
            const body = {
              source_branch: source.name,
              target_branch: target.name,
              source_head: source.head,
              target_head: target.head,
              note: f.get("note"),
            };
            const signature = JSON.stringify({
              paperId,
              action: "create",
              body,
            });
            if (retry.current?.signature !== signature)
              retry.current = { signature, key: crypto.randomUUID() };
            try {
              const r = await request<{ proposal: { id: string } }>(
                `papers/${paperId}/merges/`,
                "POST",
                body,
                retry.current.key,
              );
              retry.current = null;
              setCreating(false);
              await refresh();
              setSelected(r.proposal.id);
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Source branch
            <select
              name="source"
              aria-label="Source branch"
              defaultValue={
                branch !== "master" && !branch.startsWith("review/")
                  ? branch
                  : branches.find((b) => !b.review && b.name !== "master")?.name
              }
            >
              {branches
                .filter((b) => !b.review)
                .map((b) => (
                  <option key={b.name}>{b.name}</option>
                ))}
            </select>
          </label>
          <label>
            Target branch
            <select
              name="target"
              aria-label="Target branch"
              defaultValue="master"
            >
              {branches
                .filter((b) => !b.review)
                .map((b) => (
                  <option key={b.name}>{b.name}</option>
                ))}
            </select>
          </label>
          <label>
            Why merge these changes?
            <input name="note" required maxLength={1000} />
          </label>
          <button className="primary" disabled={busy}>
            Open merge review
          </button>
        </form>
      )}
      {!visible.length && !creating && (
        <p className="muted">
          No merge reviews here. Create a working branch to develop changes
          independently.
        </p>
      )}
      <div className="proposal-list">
        {visible.map((p) => (
          <button
            className={"proposal-item " + (selected === p.id ? "selected" : "")}
            key={p.id}
            onClick={() => {
              setSelected(p.id);
              setError("");
            }}
          >
            <GitMerge size={18} />
            <div>
              <strong>
                {p.source_branch} → {p.target_branch}
              </strong>
              <small>{p.rationale}</small>
            </div>
            <span className={"tag status-" + p.status}>{p.status}</span>
          </button>
        ))}
      </div>
      {detail && (
        <div className="merge-detail">
          <div className="section-heading">
            <div>
              <h3>
                Review: {detail.source_branch} → {detail.target_branch}
              </h3>
              <small>
                Base {detail.base.slice(0, 8)} · source{" "}
                {detail.source_head.slice(0, 8)} · target{" "}
                {detail.target_head.slice(0, 8)}
              </small>
            </div>
            <button
              className="icon"
              aria-label="Close merge review"
              onClick={() => setSelected("")}
            >
              <X size={18} />
            </button>
          </div>
          <p className="muted">
            Changed sections:{" "}
            {detail.changed_sections.join(", ") ||
              "No automatically combined changes"}
            . {detail.unresolved} unresolved conflicts.
          </p>
          <div className="merge-preview-actions">
            <button
              onClick={() => inspect(detail.target_branch, detail.target_head)}
            >
              View target
            </button>
            <button
              onClick={() => inspect(detail.source_branch, detail.source_head)}
            >
              View source
            </button>
            <button
              onClick={() => inspect(detail.review_branch, detail.review_head)}
            >
              Preview merged draft <ArrowUpRight size={14} />
            </button>
          </div>
          {detail.status === "stale" && (
            <div className="banner">
              A branch changed. Recompute the review and revisit every choice.
              {editor && (
                <button
                  disabled={busy}
                  onClick={() =>
                    void mutate(
                      "refresh",
                      {},
                      "Recomputed merge against current branch heads",
                    ).catch(() => {})
                  }
                >
                  Recompute review
                </button>
              )}
            </div>
          )}
          {detail.conflicts.map((c) => (
            <ConflictChoice
              key={c.id + detail.review_head}
              conflict={c}
              disabled={
                busy ||
                detail.status !== "open" ||
                !editor ||
                (c.root_required && !root)
              }
              save={async (choice, value, reason) => {
                await mutate(
                  "resolve",
                  { conflict_id: c.id, choice, value, reason },
                  reason,
                );
              }}
            />
          ))}
          {detail.status === "open" &&
            owner &&
            branches.some(
              (item) => item.name === detail.target_branch && item.can_edit,
            ) && (
              <form
                className="merge-approval"
                onSubmit={(e) => {
                  e.preventDefault();
                  void mutate("complete").catch(() => {});
                }}
              >
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    disabled={busy}
                    onChange={(e) => setConfirmed(e.target.checked)}
                  />
                  I reviewed the combined workspace, selected evidence, and
                  conflict decisions.
                </label>
                <label>
                  Merge note
                  <input
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    required
                    maxLength={1000}
                  />
                </label>
                <button
                  className="primary"
                  disabled={busy || !confirmed || detail.unresolved > 0}
                >
                  <GitMerge size={16} /> Merge into {detail.target_branch}
                </button>
                <small>
                  This records the destination owner's review. Experimental
                  results remain unverified.
                </small>
              </form>
            )}
          {detail.status === "open" && !owner && (
            <p className="muted">
              The destination branch owner or an authorized agent completes this
              merge.
            </p>
          )}
          {detail.status === "open" &&
            owner &&
            !branches.some(
              (item) => item.name === detail.target_branch && item.can_edit,
            ) && (
              <p className="muted">
                Only the destination owner and authorized agents can merge here.
                Master belongs to root and authorized root agents.
              </p>
            )}
          <div className="merge-discussion">
            <h3>
              <MessageSquare size={15} /> Review discussion
            </h3>
            {detail.discussion.map((c) => (
              <div className="comment" key={c.id}>
                <strong>{c.actor.label}</strong>
                <p>{c.body}</p>
              </div>
            ))}
            {["open", "stale"].includes(detail.status) && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void mutate(
                    "comment",
                    { body: message },
                    "Commented on merge review",
                  ).catch(() => {});
                }}
              >
                <label>
                  Comment on this merge
                  <textarea
                    required
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                  />
                </label>
                <button disabled={busy}>Post review comment</button>
              </form>
            )}
          </div>
          {editor && ["open", "stale"].includes(detail.status) && (
            <button
              className="subtle"
              disabled={busy}
              onClick={() =>
                void mutate(
                  "cancel",
                  {},
                  "Cancelled this merge proposal; retained its review history",
                ).catch(() => {})
              }
            >
              Cancel proposal
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function ConflictChoice({
  conflict: c,
  disabled,
  save,
}: {
  conflict: Difference;
  disabled: boolean;
  save: (choice: string, value: string, reason: string) => Promise<void>;
}) {
  const [choice, setChoice] = useState(c.resolution?.choice || ""),
    [value, setValue] = useState(
      typeof c.resolution?.value === "string" ? c.resolution.value : "",
    ),
    [reason, setReason] = useState(c.resolution?.reason || "");
  const custom =
    c.kind === "content" &&
    typeof c.target === "string" &&
    typeof c.source === "string" &&
    [
      "title",
      "description",
      "question",
      "summary",
      "conclusions",
      "owner",
      "body",
    ].includes(c.path.at(-1) || "");
  return (
    <article className="conflict-card">
      <div className="section-heading">
        <strong>{c.path.join(" / ")}</strong>
        <span className="tag">{c.resolution ? "Decision saved" : c.kind}</span>
      </div>
      {c.root_required && (
        <p className="root-note">
          Deletion or restoration of deleted content requires a decision by
          human root.
        </p>
      )}
      <div className="conflict-values">
        {(["base", "target", "source"] as const).map((side) => (
          <div key={side}>
            <small>
              {side === "base"
                ? "Common ancestor"
                : side === "target"
                  ? "Target branch"
                  : "Source branch"}
            </small>
            <pre>{describe(c[side], c.missing[side])}</pre>
          </div>
        ))}
      </div>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await save(choice, value, reason);
          } catch {
            /* parent displays error; preserve choices */
          }
        }}
      >
        <label>
          Conflict choice
          <select
            required
            value={choice}
            onChange={(e) => setChoice(e.target.value)}
            disabled={disabled}
          >
            <option value="">Choose a resolution</option>
            {!c.missing.target && <option value="target">Use target</option>}
            {!c.missing.source && <option value="source">Use source</option>}
            {custom && <option value="custom">Write combined text</option>}
          </select>
        </label>
        {choice === "custom" && (
          <label>
            Combined text
            <textarea
              value={value}
              onChange={(e) => setValue(e.target.value)}
              required
              disabled={disabled}
            />
          </label>
        )}
        <label>
          Reason for this choice
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
            maxLength={1000}
            disabled={disabled}
          />
        </label>
        <button disabled={disabled || !choice}>Save decision</button>
        {c.resolution && (
          <small>
            Saved by {c.resolution.actor.label}: {c.resolution.reason}
          </small>
        )}
      </form>
    </article>
  );
}

type GraphRecord = {
  id: string;
  branch: string;
  parent: string | null;
  parents?: string[];
  sequence: number;
  note: string;
  actor: { label: string };
  created_at: string;
  git_commit: string;
};
export function HistoryGraph({
  records,
  selected,
  inspect,
  checkout,
}: {
  records: GraphRecord[];
  selected: string;
  inspect: (branch: string, commit: string) => void;
  checkout: (branch: string, commit: string) => void;
}) {
  const selectedCommit = records.find((record) => record.id === selected);
  const names = [
    ...new Set(
      records
        .slice()
        .reverse()
        .map((r) => r.branch),
    ),
  ];
  const x = (name: string) => 18 + names.indexOf(name) * 18;
  const row = 92,
    width = Math.max(55, names.length * 18 + 18),
    positions = new Map(
      records.map((r, i) => [r.id, { x: x(r.branch), y: i * row + row / 2 }]),
    );
  const colors = [
    "#448570",
    "#5d85aa",
    "#b78a59",
    "#9982b0",
    "#739f9e",
    "#aa7c83",
  ];
  return (
    <div className="card history">
      <div className="branch-label">
        <GitBranch size={16} /> Branch history{" "}
        <span>
          {records.length} commits · {names.length} branches
        </span>
      </div>
      {selectedCommit && (
        <div className="history-checkout">
          <div>
            <strong>Selected commit · {selectedCommit.id.slice(0, 8)}</strong>
            <p>{selectedCommit.note}</p>
            <small>
              {selectedCommit.branch} · {selectedCommit.actor.label}
            </small>
          </div>
          <button
            className="primary"
            onClick={() => checkout(selectedCommit.branch, selectedCommit.id)}
          >
            Check out this commit <ArrowUpRight size={16} />
          </button>
          <small className="history-checkout-help">
            Open the paper, experiments and tabs saved at this revision.
          </small>
        </div>
      )}
      <div className="graph-scroll">
        <div className="graph-body" style={{ paddingLeft: width }}>
          <svg
            className="commit-graph"
            width={width}
            height={records.length * row}
            aria-label="Commit graph with branch and merge connections"
          >
            {records.flatMap((r) => {
              const a = positions.get(r.id)!;
              return (r.parents || (r.parent ? [r.parent] : [])).map(
                (parent) => {
                  const b = positions.get(parent);
                  if (!b) return null;
                  return (
                    <path
                      key={r.id + parent}
                      d={`M${a.x},${a.y} C${a.x},${a.y + row / 2} ${b.x},${b.y - row / 2} ${b.x},${b.y}`}
                      fill="none"
                      stroke={colors[names.indexOf(r.branch) % colors.length]}
                      strokeWidth="1.5"
                      opacity=".65"
                    />
                  );
                },
              );
            })}
            {records.map((r) => {
              const p = positions.get(r.id)!;
              return (
                <circle
                  key={r.id}
                  cx={p.x}
                  cy={p.y}
                  r={r.id === selected ? 6 : 4}
                  fill={
                    r.id === selected
                      ? colors[names.indexOf(r.branch) % colors.length]
                      : "white"
                  }
                  stroke={colors[names.indexOf(r.branch) % colors.length]}
                  strokeWidth="2"
                />
              );
            })}
          </svg>
          {records.map((r) => (
            <button
              key={r.id}
              className={
                "history-row graph-row " + (r.id === selected ? "chosen" : "")
              }
              onClick={() => inspect(r.branch, r.id)}
            >
              <div>
                <strong>{r.note}</strong>
                <small>
                  {r.branch.startsWith("review/") ? "merge review" : r.branch} ·{" "}
                  {r.actor.label} · {new Date(r.created_at).toLocaleString()}
                </small>
                <code>Git {r.git_commit.slice(0, 10)}</code>
              </div>
              <code>{r.id.slice(0, 8)}</code>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
