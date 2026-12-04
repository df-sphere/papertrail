import { useEffect, useRef, useState } from "react";
import { RefreshCw, Plus, ArrowUpRight } from "lucide-react";
import type { Request } from "./AgentPermissions";
import {
  commentAuthor,
  recipientLabel,
  type CommentActor,
  type Recipient,
} from "./comments";
import { stagingRead, stagingRequest } from "./stagingRequests";
import { matchesPendingFocus } from "./pendingLinks";
import { requestLabels, type RequestTags } from "./conversationRequests";

export type PendingItem = Partial<RequestTags> & {
  anchor?: import("./anchors").Anchor;
  id: string;
  kind: "comment" | "draft" | "merge" | "reminder" | "approval" | "room_access";
  message_id?: string;
  access_request_id?: string;
  can_decide?: boolean;
  can_cancel?: boolean;
  title: string;
  body?: string;
  actor?: CommentActor;
  recipient?: Recipient;
  general?: boolean;
  status: string;
  created_at: string;
  branch?: string;
  source_branch?: string;
  branches?: string[];
  target?: { kind: string; id: string };
  thread_id?: string;
  comment_id?: string;
  origin_commit?: string;
  source?: string;
  room_id?: string;
  room_title?: string;
  review_url?: string;
  stale?: boolean;
  can_approve?: boolean;
  legacy?: boolean;
  review_id?: string;
  reminder_id?: string;
  notes?: string;
  revision?: number;
  can_edit?: boolean;
};
type Inbox = {
  paper_id: string;
  viewer_id: string;
  user: { id: string; username: string };
  can_choose_user: boolean;
  users: { id: string; username: string }[];
  items: PendingItem[];
  total: number;
  next_offset: number | null;
  counts: Record<string, number>;
  pending_count: number;
};
const names = {
  comment: "All comments",
  general_comment: "General comments",
  tagged_comment: "Tagged conversations",
  draft: "Draft approvals",
  merge: "Merge reviews",
  reminder: "Reminders",
  approval: "Agent approvals",
  room_access: "Room access requests",
};
const statuses: Record<string, string> = {
  pending: "Awaiting approval",
  open: "Open",
  in_progress: "In progress",
  done: "Done",
  draft: "Preparing review",
  ready: "Ready for approval",
  changes_requested: "Changes requested",
  stale: "Needs update",
};

export function Pending({
  paperId,
  request,
  onCount,
  openComment,
  openLegacy,
  focus = "",
}: {
  paperId: string;
  request: Request;
  onCount: (count: number) => void;
  openComment: (item: PendingItem) => void;
  openLegacy: (item: PendingItem) => void;
  focus?: string;
}) {
  const [data, setData] = useState<Inbox | null>(null),
    [user, setUser] = useState(""),
    [kind, setKind] = useState("");
  const [done, setDone] = useState(false),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false),
    [version, setVersion] = useState(0),
    [editing, setEditing] = useState<PendingItem | "new" | null>(null);
  const gate = useRef(false),
    generation = useRef(0),
    retry = useRef<{ signature: string; key: string } | null>(null);
  const countRef = useRef(onCount);
  countRef.current = onCount;
  const focusedCard = useRef<HTMLElement>(null),
    focusedOnce = useRef("");
  useEffect(() => {
    if (focus && focusedCard.current && focusedOnce.current !== focus) {
      focusedOnce.current = focus;
      focusedCard.current.scrollIntoView({ block: "center" });
      focusedCard.current.focus({ preventScroll: true });
    }
  }, [data, focus]);
  const query = `papers/${paperId}/pending/?user_id=${encodeURIComponent(user)}&kind=${kind}&include_done=${done ? 1 : 0}&focus=${encodeURIComponent(focus)}`;
  // An omitted user is the signed-in account, resolved only by the server.
  const endpoint = user ? query : query.replace("user_id=&", "");
  useEffect(() => {
    setData(null);
  }, [endpoint]);
  useEffect(() => {
    const controller = new AbortController(),
      current = ++generation.current;
    setLoading(true);
    setError("");
    void stagingRead(
      (signal) =>
        request<Inbox>(endpoint, "GET", undefined, undefined, { signal }),
      { signal: controller.signal, label: "Pending list" },
    )
      .then((value) => {
        if (current === generation.current) {
          setData(value);
          if (value.user.id === value.viewer_id)
            countRef.current(value.pending_count);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted && current === generation.current)
          setError(e.message);
      })
      .finally(() => {
        if (current === generation.current) setLoading(false);
      });
    return () => {
      controller.abort();
      generation.current++;
    };
  }, [endpoint, version]);
  useEffect(() => {
    if (editing || busy || (data?.items.length || 0) > 50) return;
    const timer = setInterval(() => setVersion((v) => v + 1), 30000);
    return () => clearInterval(timer);
  }, [editing, busy, data?.items.length]);
  async function write(path: string, body: unknown) {
    if (gate.current) return;
    gate.current = true;
    setBusy(true);
    setError("");
    const signature = JSON.stringify({ path, body });
    if (retry.current?.signature !== signature)
      retry.current = { signature, key: crypto.randomUUID() };
    try {
      await stagingRequest((signal) =>
        request(path, "POST", body, retry.current!.key, { signal }),
      );
      retry.current = null;
      setEditing(null);
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="personal-pending" aria-label="Personal Pending">
      <div className="section-heading">
        <div>
          <h2>Pending</h2>
          <p>
            Comments addressed to you, your agents or General, plus your review
            requests, room access requests and reminders across this paper’s
            branches. Chat messages appear here only when you or your agents are
            tagged.
          </p>
        </div>
        <button
          disabled={busy || !!editing || loading}
          onClick={() => setVersion((v) => v + 1)}
        >
          <RefreshCw size={15} />
          Refresh Pending
        </button>
      </div>
      {kind === "general_comment" && (
        <p className="muted">
          Comments addressed to General stay pending for everyone in this paper
          until the discussion is resolved.
        </p>
      )}
      <div className="action-filters">
        {data?.can_choose_user && (
          <label>
            View Pending for
            <select
              aria-label="View Pending for"
              disabled={busy || !!editing}
              value={data.user.id}
              onChange={(e) => {
                setUser(e.target.value);
                setEditing(null);
              }}
            >
              {data.users.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.username}
                  {item.id === data.viewer_id ? " (you)" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Action type
          <select
            aria-label="Action type"
            disabled={busy || !!editing}
            value={kind}
            onChange={(e) => setKind(e.target.value)}
          >
            <option value="">All actions</option>
            {Object.entries(names).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={done}
            disabled={busy || !!editing}
            onChange={(e) => setDone(e.target.checked)}
          />
          Show completed reminders
        </label>
      </div>
      {error && (
        <div className="banner error" role="alert">
          {error}{" "}
          <button disabled={busy} onClick={() => setVersion((v) => v + 1)}>
            Retry Pending
          </button>
        </div>
      )}
      {loading && <p role="status">Loading Pending…</p>}
      {data && (
        <>
          <div className="action-counts">
            {Object.entries(names).map(([key, label]) => (
              <button
                key={key}
                disabled={busy || !!editing}
                aria-pressed={kind === key}
                onClick={() => setKind(kind === key ? "" : key)}
              >
                <strong>{data.counts[key]}</strong>
                {label}
              </button>
            ))}
          </div>
          <div className="section-heading">
            <p>
              {data.user.username} · {data.pending_count} pending actions
            </p>
            {data.user.id === data.viewer_id && (
              <button
                disabled={busy || !!editing}
                onClick={() => setEditing("new")}
              >
                <Plus size={15} />
                Add reminder
              </button>
            )}
          </div>
          {!data.items.length && !editing && !loading && !error && (
            <p className="empty">
              {kind === "general_comment"
                ? "No unresolved General comments in this paper."
                : "No pending actions in this view."}
            </p>
          )}
          {focus &&
            !loading &&
            !data.items.some((item) => matchesPendingFocus(item, focus)) && (
              <p role="status">
                This notification is no longer pending in this view. It may have
                been resolved, or your access may have changed.
              </p>
            )}
          {data.items.map((item) => (
            <article
              className={`card action-item${matchesPendingFocus(item, focus) ? " email-notification-focus" : ""}`}
              key={item.id}
              ref={matchesPendingFocus(item, focus) ? focusedCard : undefined}
              tabIndex={-1}
            >
              <div className="section-heading">
                <span className="eyebrow">
                  {item.kind === "comment"
                    ? item.general
                      ? "General comment"
                      : "Addressed comment"
                    : names[item.kind]}
                </span>
                <span className="tag">
                  {item.stale
                    ? "Needs update"
                    : statuses[item.status] || item.status}
                </span>
              </div>
              <h3>{item.title}</h3>
              {item.kind === "comment" && (
                <>
                  <p className="action-context">
                    {item.actor && commentAuthor(item.actor)} →{" "}
                    {recipientLabel(item.recipient)} ·{" "}
                    {item.source === "room"
                      ? `Chat / ${item.room_title}`
                      : item.branch}
                  </p>
                  {item.body !== item.title && (
                    <p className="comment-body">{item.body}</p>
                  )}
                  {item.general && (
                    <p className="muted">
                      Includes a comment to General; pending for all paper
                      participants.
                    </p>
                  )}
                  {requestLabels(
                    item,
                    data.user.id === data.viewer_id
                      ? "you"
                      : data.user.username,
                  ).map((label) => (
                    <span className="tag request-tag" key={label}>
                      {label}
                    </span>
                  ))}
                  {!!item.branches && item.branches.length > 1 && (
                    <small>
                      Visible on {item.branches.length} branches; listed once
                      here.
                    </small>
                  )}
                  <button onClick={() => openComment(item)}>
                    Open discussion <ArrowUpRight size={14} />
                  </button>
                </>
              )}
              {item.kind === "room_access" && (
                <>
                  {item.body && <p className="comment-body">{item.body}</p>}
                  <p className="muted">
                    Visible to all paper collaborators until a room member
                    decides or the requester cancels.
                  </p>
                  <div className="inline">
                    <button onClick={() => openComment(item)}>
                      Open room <ArrowUpRight size={14} />
                    </button>
                    {(item.can_decide ? ["approve", "decline"] : [])
                      .concat(item.can_cancel ? ["cancel"] : [])
                      .map((action) => (
                        <button
                          key={action}
                          disabled={busy}
                          onClick={() =>
                            void write(
                              `papers/${paperId}/rooms/${item.room_id}/access-requests/${item.access_request_id}/`,
                              { action, expected_revision: item.revision },
                            )
                          }
                        >
                          {action === "approve"
                            ? "Approve access"
                            : action === "decline"
                              ? "Decline"
                              : "Cancel request"}
                        </button>
                      ))}
                  </div>
                </>
              )}
              {(item.kind === "draft" || item.kind === "merge") && (
                <>
                  <p>
                    {item.source_branch
                      ? `${item.source_branch} → `
                      : "Destination: "}
                    {item.branch}
                  </p>
                  {!item.legacy && (
                    <p>
                      {item.can_approve
                        ? "Your approval is required before publication."
                        : "You proposed this merge. Prepare the review or follow the destination owner’s decision."}
                    </p>
                  )}
                  {item.review_url ? (
                    <a className="button" href={item.review_url}>
                      {item.kind === "merge"
                        ? "Open merge review"
                        : "Review draft"}{" "}
                      <ArrowUpRight size={14} />
                    </a>
                  ) : (
                    <button onClick={() => openLegacy(item)}>
                      Open retained merge review
                    </button>
                  )}
                </>
              )}
              {item.kind === "approval" && (
                <p>
                  {item.review_url ? (
                    <a className="button" href={item.review_url}>
                      Review agent request
                    </a>
                  ) : (
                    "Awaiting this user’s approval."
                  )}
                </p>
              )}
              {item.kind === "reminder" && (
                <>
                  {item.notes && <p className="comment-body">{item.notes}</p>}
                  <div className="inline">
                    <label>
                      Status
                      <select
                        aria-label={`Reminder status: ${item.title}`}
                        value={item.status}
                        disabled={busy || !!editing || !item.can_edit}
                        onChange={(e) =>
                          void write(
                            `papers/${paperId}/reminders/${item.reminder_id}/`,
                            {
                              status: e.target.value,
                              expected_revision: item.revision,
                            },
                          )
                        }
                      >
                        <option value="open">Open</option>
                        <option value="in_progress">In progress</option>
                        <option value="done">Done</option>
                      </select>
                    </label>
                    {item.can_edit && (
                      <button
                        disabled={busy || !!editing}
                        onClick={() => setEditing(item)}
                      >
                        Edit reminder
                      </button>
                    )}
                  </div>
                </>
              )}
            </article>
          ))}
          {data.next_offset !== null && (
            <button
              disabled={busy || loading}
              onClick={async () => {
                const current = generation.current;
                setBusy(true);
                setError("");
                try {
                  const next = await request<Inbox>(
                    endpoint + `&offset=${data.next_offset}`,
                  );
                  if (current === generation.current)
                    setData({
                      ...next,
                      items: [
                        ...data.items,
                        ...next.items.filter(
                          (item) =>
                            !data.items.some((old) => old.id === item.id),
                        ),
                      ],
                    });
                } catch (e) {
                  if (current === generation.current)
                    setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Load more actions ({data.total})
            </button>
          )}
        </>
      )}
      {editing && (
        <form
          className="card reminder-form"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            void write(
              `papers/${paperId}/reminders/${editing === "new" ? "" : editing.reminder_id + "/"}`,
              {
                title: f.get("title"),
                notes: f.get("notes"),
                ...(editing === "new"
                  ? {}
                  : { expected_revision: editing.revision }),
              },
            );
          }}
        >
          <h3>{editing === "new" ? "New reminder" : "Edit reminder"}</h3>
          <label>
            Reminder title
            <input
              name="title"
              required
              maxLength={240}
              disabled={busy}
              defaultValue={editing === "new" ? "" : editing.title}
            />
          </label>
          <label>
            Reminder notes
            <textarea
              name="notes"
              maxLength={10000}
              disabled={busy}
              defaultValue={editing === "new" ? "" : editing.notes}
            />
          </label>
          <p>
            Saved to your account for this paper. A reminder does not start an
            agent or create a paper commit.
          </p>
          <div className="inline">
            <button
              type="button"
              disabled={busy}
              onClick={() => setEditing(null)}
            >
              Cancel reminder
            </button>
            <button className="primary" disabled={busy}>
              {busy ? "Saving…" : "Save reminder"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
