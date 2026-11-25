import { useEffect, useRef, useState } from "react";
import { GitMerge, X } from "lucide-react";
import { commentAuthor, type CommentActor } from "./comments";
import type { ConflictLink } from "./conflictLinks";

type Item = ConflictLink & {
  paper_title: string;
  branch: string;
  incoming_actor: CommentActor;
  note: string;
  created_at: string;
  stale: boolean;
};
type Snapshot = { count: number; items: Item[] };

export function ConflictInbox({
  request,
  openReview,
  blocked,
}: {
  request: <T>(path: string) => Promise<T>;
  openReview: (review: ConflictLink) => Promise<void>;
  blocked: boolean;
}) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [open, setOpen] = useState(false),
    [error, setError] = useState("");
  const [opening, setOpening] = useState(false),
    [openError, setOpenError] = useState("");
  const dialog = useRef<HTMLDivElement>(null),
    trigger = useRef<HTMLButtonElement>(null);
  const refresh = useRef<() => void>(() => {});
  const alive = useRef(true);
  useEffect(() => {
    let live = true,
      pending = false;
    alive.current = true;
    async function poll() {
      if (pending || !live) return;
      pending = true;
      try {
        const value = await request<Snapshot>("conflicts/");
        if (live) {
          setSnapshot(value);
          setError("");
        }
      } catch {
        if (live)
          setError(
            "Conflict status is unavailable. Retry to check for saved reviews.",
          );
      } finally {
        pending = false;
      }
    }
    refresh.current = () => void poll();
    void poll();
    const timer = setInterval(() => void poll(), 3000);
    window.addEventListener("focus", refresh.current);
    return () => {
      live = false;
      alive.current = false;
      clearInterval(timer);
      window.removeEventListener("focus", refresh.current);
    };
  }, [request]);
  useEffect(() => {
    if (open) dialog.current?.focus();
  }, [open]);
  function close() {
    if (opening) return;
    setOpen(false);
    trigger.current?.focus();
  }
  return (
    <>
      <button
        ref={trigger}
        className="global-conflicts"
        disabled={blocked}
        aria-label={
          error
            ? "Conflicts · status unavailable"
            : `Conflicts · ${snapshot?.count ?? "checking"} pending`
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          setOpen(true);
          setOpenError("");
          refresh.current();
        }}
      >
        <GitMerge size={16} /> Conflicts
        <span
          className={error ? "conflict-count unavailable" : "conflict-count"}
          aria-hidden="true"
        >
          {error ? "!" : (snapshot?.count ?? "…")}
        </span>
      </button>
      {open && (
        <div className="conflict-overlay">
          <div
            ref={dialog}
            tabIndex={-1}
            role="dialog"
            aria-modal="true"
            aria-label="Your conflicts"
            className="conflict-dialog global-conflict-dialog"
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.stopPropagation();
                close();
              }
              if (event.key !== "Tab") return;
              const elements = Array.from(
                dialog.current?.querySelectorAll<HTMLElement>(
                  "button:not(:disabled),a[href]",
                ) || [],
              );
              const first = elements[0],
                last = elements.at(-1);
              if (!first) {
                event.preventDefault();
                dialog.current?.focus();
                return;
              }
              if (
                event.shiftKey &&
                (document.activeElement === first ||
                  document.activeElement === dialog.current)
              ) {
                event.preventDefault();
                last?.focus();
              } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first?.focus();
              }
            }}
          >
            <header>
              <div>
                <p className="eyebrow">Across your papers and branches</p>
                <h2>Your conflicts</h2>
              </div>
              <button
                aria-label="Close conflict list"
                onClick={close}
                disabled={opening}
              >
                <X size={18} />
              </button>
            </header>
            <p className="muted">
              Saved submissions waiting for your decision. Opening a review
              keeps both versions available.
            </p>
            {error && (
              <div role="alert" className="banner error">
                {error}
                <button onClick={() => refresh.current()}>Retry</button>
              </div>
            )}
            {openError && (
              <div role="alert" className="banner error">
                {openError}
              </div>
            )}
            {!snapshot && !error && (
              <p role="status">Checking for conflicts…</p>
            )}
            {snapshot?.count === 0 && !error && (
              <div className="empty">
                <GitMerge size={28} />
                <h3>No conflicts waiting</h3>
                <p>New competing saves will appear here automatically.</p>
              </div>
            )}
            {snapshot && error && (
              <p className="muted">Showing the last successful check.</p>
            )}
            <div className="global-conflict-list">
              {snapshot?.items.map((item) => (
                <article className="global-conflict-item" key={item.id}>
                  <h3>{item.paper_title}</h3>
                  <code>{item.branch}</code>
                  <p>
                    <strong>
                      Submitted by {commentAuthor(item.incoming_actor)}
                    </strong>
                  </p>
                  <p>{item.note}</p>
                  <div className="global-conflict-footer">
                    <small>
                      {new Date(item.created_at).toLocaleString()}
                      {item.stale &&
                        " · Branch advanced; refresh comparison in review"}
                    </small>
                    <button
                      className="primary"
                      disabled={opening}
                      onClick={async () => {
                        setOpening(true);
                        setOpenError("");
                        try {
                          await openReview(item);
                          if (alive.current) setOpen(false);
                        } catch (problem) {
                          if (alive.current)
                            setOpenError((problem as Error).message);
                        } finally {
                          if (alive.current) setOpening(false);
                        }
                      }}
                    >
                      Open review
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
