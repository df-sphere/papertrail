import { useState } from "react";
import type { AnchorInput, AnchoredThread, Placement } from "./anchors";
import { recipientCommand, type Recipient } from "./comments";

export function AnchorComment({
  anchor,
  thread,
  participants,
  save,
  cancel,
  busy,
}: {
  anchor: AnchorInput;
  thread?: { id: string; version: string };
  participants: Recipient[];
  save: (command: Record<string, unknown>) => Promise<void>;
  cancel: () => void;
  busy: boolean;
}) {
  const [body, setBody] = useState(""),
    [recipient, setRecipient] = useState("general"),
    [error, setError] = useState("");
  return (
    <form
      className="anchor-composer card"
      aria-label={thread ? "Reattach discussion" : "Comment on selection"}
      onSubmit={async (event) => {
        event.preventDefault();
        setError("");
        try {
          await save(
            thread
              ? {
                  type: "reanchor",
                  id: thread.id,
                  expected_version: thread.version,
                  anchor,
                }
              : {
                  type: "comment",
                  target: { kind: "paper", id: "paper" },
                  body,
                  recipient: recipientCommand(recipient, participants),
                  anchor,
                },
          );
          cancel();
        } catch (e) {
          setError((e as Error).message);
        }
      }}
    >
      <h3>{thread ? "Confirm new location" : "Comment on selection"}</h3>
      <small>
        {anchor.kind === "text" ? "Selected passage" : "Selected area"} · Page{" "}
        {anchor.page}
      </small>
      {anchor.quote && <blockquote>{anchor.quote}</blockquote>}
      {thread ? (
        <p>
          The original location and discussion remain in history. This records a
          new attachment without resolving the comment.
        </p>
      ) : (
        <>
          <label>
            Your comment
            <textarea
              autoFocus
              required
              maxLength={10000}
              value={body}
              disabled={busy}
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
          <label>
            To
            <select
              aria-label="Selected passage recipient"
              value={recipient}
              disabled={busy}
              onChange={(e) => setRecipient(e.target.value)}
            >
              <option value="general">General</option>
              {participants
                .filter((p) => p.kind !== "general")
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
            </select>
          </label>
          <small>Visible to everyone with access to this paper.</small>
        </>
      )}
      {error && (
        <p className="banner error" role="alert">
          {error}
        </p>
      )}
      <div className="inline">
        <button type="button" disabled={busy} onClick={cancel}>
          Cancel selection comment
        </button>
        <button className="primary" disabled={busy}>
          {busy
            ? "Saving…"
            : thread
              ? "Save new location"
              : "Post anchored comment"}
        </button>
      </div>
    </form>
  );
}

export function AnchorNote({
  thread,
  number,
  placement,
  open,
  reattach,
  disabled,
}: {
  thread: AnchoredThread;
  number: number;
  placement?: Placement;
  open: (original: boolean) => void;
  reattach: () => void;
  disabled: boolean;
}) {
  if (!thread.anchor) return null;
  const original = thread.anchor,
    current = thread.display_anchor || original;
  const status = placement?.status || "checking";
  const messages = {
    exact: `Page ${placement?.page || current.page}`,
    relocated: `Passage found on page ${placement?.page} in this revision`,
    needs_review: "Location needs review",
    checking: "Checking passage location…",
  };
  return (
    <div className="anchor-note">
      <div className="anchor-controls">
        {placement?.page ? (
          <button
            type="button"
            className="anchor-jump"
            aria-label={`Show comment ${number} on paper`}
            title={`Comment ${number} · ${messages[status]}. Highlight its location on the paper.`}
            onClick={() => open(false)}
          >
            <span className="comment-number" aria-hidden="true">
              {number}
            </span>
            <span className="anchor-page">Page {placement.page}</span>
            <span className="anchor-jump-label">Show on paper</span>
          </button>
        ) : (
          <div className="anchor-label">
            <span className="comment-number" aria-label={`Comment ${number}`}>
              {number}
            </span>
            <strong>{messages[status]}</strong>
          </div>
        )}
        {status === "relocated" && (
          <span className="anchor-location-status" title={messages.relocated}>
            Moved
          </span>
        )}
        {status === "needs_review" && (
          <>
            <button type="button" onClick={() => open(true)}>
              View original {original.kind === "text" ? "passage" : "area"}
            </button>
            <button type="button" disabled={disabled} onClick={reattach}>
              Reattach
            </button>
          </>
        )}
      </div>
      {original.quote && <blockquote>{original.quote}</blockquote>}
      {status === "needs_review" && (
        <p>
          The passage or PDF changed. The discussion is still open unless
          explicitly resolved.
        </p>
      )}
      {current.commit_id !== original.commit_id && (
        <small>Attachment updated; the original reference is retained.</small>
      )}
    </div>
  );
}
