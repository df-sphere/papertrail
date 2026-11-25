import { useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowLeft, ArrowRight, Check, GitMerge, X } from "lucide-react";
import { commentAuthor, type CommentActor } from "./comments";

type Request = <T>(
  path: string,
  method?: string,
  body?: unknown,
  key?: string,
) => Promise<T>;
type Choice = { choice: string; value?: string };
type Difference = {
  id: string;
  path: string[];
  kind: string;
  base: unknown;
  current: unknown;
  incoming: unknown;
  missing: Record<string, boolean>;
  allow_custom: boolean;
  resolution: Choice | null;
};
type Summary = {
  id: string;
  branch: string;
  base_commit: string;
  target_commit: string;
  incoming_actor: CommentActor;
  current_actor: CommentActor;
  note: string;
  revision: number;
  status: string;
  result_commit: string;
  stale: boolean;
  can_resolve: boolean;
};
type Detail = Summary & {
  conflicts: Difference[];
  remaining: number;
  incoming_files: { sha256: string; name: string; media_type: string }[];
  state: {
    title: string;
    description: string;
    manuscript: null | {
      source?: { body: string; title: string; format: string };
    };
    experiments: Record<string, { title: string; deleted?: unknown }>;
    tabs?: Record<string, { title: string }>;
  };
};
type Props = {
  paperId: string;
  branch: string;
  active: string;
  select: (id: string) => void;
  request: Request;
  completed: (branch: string) => Promise<void>;
  renderPdf: (url: string) => ReactNode;
};
const words = (text: string) =>
  text.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

function Value({
  value,
  missing = false,
}: {
  value: unknown;
  missing?: boolean;
}) {
  if (missing) return <p className="muted">Removed / not present</p>;
  if (value === null || value === undefined)
    return <p className="muted">Not set</p>;
  if (typeof value !== "object")
    return <pre className="conflict-value">{String(value)}</pre>;
  if (Array.isArray(value))
    return (
      <div className="conflict-collection">
        {value.length ? (
          value.map((item, i) => <Value key={i} value={item} />)
        ) : (
          <p className="muted">None</p>
        )}
      </div>
    );
  const item = value as Record<string, unknown>;
  if (Array.isArray(item.columns) && Array.isArray(item.rows))
    return (
      <div className="conflict-table">
        <table>
          <thead>
            <tr>
              {item.columns.map((c, i) => (
                <th key={i}>
                  {typeof c === "string"
                    ? c
                    : String((c as Record<string, unknown>).name || "Column")}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {item.rows.map((row, i) => (
              <tr key={i}>
                {(row as unknown[]).map((cell, j) => (
                  <td key={j}>{String(cell ?? "")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  if (item.sha256)
    return (
      <p>
        {String(item.name || "Retained file")}{" "}
        {item.media_type ? `(${String(item.media_type)})` : ""}
      </p>
    );
  return (
    <dl className="conflict-object">
      {Object.entries(item)
        .filter(
          ([key]) =>
            ![
              "id",
              "actor",
              "sha256",
              "size",
              "source_sha256",
              "renderer",
              "build",
            ].includes(key),
        )
        .map(([key, child]) => (
          <div key={key}>
            <dt>{words(key)}</dt>
            <dd>
              <Value value={child} />
            </dd>
          </div>
        ))}
    </dl>
  );
}

export function ConflictReviews({
  paperId,
  branch,
  active,
  select,
  request,
  completed,
  renderPdf,
}: Props) {
  const [rows, setRows] = useState<Summary[]>([]),
    [detail, setDetail] = useState<Detail | null>(null);
  const [index, setIndex] = useState(0),
    [custom, setCustom] = useState(""),
    [customDirty, setCustomDirty] = useState(false);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [listError, setListError] = useState("");
  const [note, setNote] = useState(""),
    [confirmed, setConfirmed] = useState(false),
    [pdf, setPdf] = useState("");
  const dialog = useRef<HTMLDivElement>(null),
    alive = useRef(true),
    activeRef = useRef(active),
    loadGeneration = useRef(0);
  const retry = useRef<{ signature: string; key: string } | null>(null);
  activeRef.current = active;
  const path = `papers/${paperId}/conflicts/`;
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  useEffect(() => {
    let live = true,
      pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const value = await request<Summary[]>(
          path + "?branch=" + encodeURIComponent(branch),
        );
        if (live) {
          setRows(value);
          setListError("");
        }
      } catch (e) {
        if (live) setListError((e as Error).message);
      } finally {
        pending = false;
      }
    }
    void refresh();
    const timer = setInterval(() => void refresh(), 3000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [paperId, branch]);
  async function reload() {
    const id = activeRef.current,
      gen = ++loadGeneration.current;
    if (!id) return;
    setBusy(true);
    setError("");
    try {
      const value = await request<Detail>(path + id + "/");
      if (
        alive.current &&
        id === activeRef.current &&
        gen === loadGeneration.current
      ) {
        setDetail(value);
        const next = value.conflicts.findIndex((c) => !c.resolution);
        setIndex(next < 0 ? value.conflicts.length : next);
        setNote("Resolve competing changes: " + value.note);
        setConfirmed(false);
        setCustomDirty(false);
      }
    } catch (e) {
      if (alive.current && id === activeRef.current)
        setError((e as Error).message);
    } finally {
      if (
        alive.current &&
        id === activeRef.current &&
        gen === loadGeneration.current
      )
        setBusy(false);
    }
  }
  useEffect(() => {
    setDetail(null);
    setError("");
    retry.current = null;
    void reload();
    return () => {
      loadGeneration.current++;
    };
  }, [active]);
  useEffect(() => {
    setPdf("");
  }, [active, detail?.revision]);
  useEffect(
    () => () => {
      if (pdf) URL.revokeObjectURL(pdf);
    },
    [pdf],
  );
  const item = detail?.conflicts[index];
  useEffect(() => {
    setCustom(
      item?.resolution?.choice === "custom"
        ? item.resolution.value || ""
        : typeof item?.current === "string"
          ? item.current
          : "",
    );
    setCustomDirty(false);
  }, [item?.id, detail?.revision]);
  useEffect(() => {
    if (!active) return;
    const old = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    return () => old?.focus();
  }, [active]);
  useEffect(() => {
    if (!customDirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [customDirty]);
  function close() {
    if (busy) return;
    if (
      !customDirty ||
      window.confirm(
        "Discard the unsaved combined text? Your saved review decisions and original submission remain available.",
      )
    )
      select("");
  }
  async function act(action: string, extra: Record<string, unknown> = {}) {
    if (!detail || busy) return;
    const id = active,
      body = { action, expected_revision: detail.revision, ...extra },
      signature = JSON.stringify({ id, body });
    if (retry.current?.signature !== signature)
      retry.current = { signature, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      const value = await request<Detail>(
        path + id + "/",
        "POST",
        body,
        retry.current.key,
      );
      if (!alive.current || id !== activeRef.current) return;
      retry.current = null;
      setDetail(value);
      setCustomDirty(false);
      setConfirmed(false);
      const next = value.conflicts.findIndex((c) => !c.resolution);
      setIndex(next < 0 ? value.conflicts.length : next);
      if (value.status !== "pending") {
        setRows((current) => current.filter((r) => r.id !== id));
        if (value.status === "resolved") await completed(value.branch);
      }
    } catch (e) {
      if (alive.current && id === activeRef.current)
        setError((e as Error).message);
    } finally {
      if (alive.current && id === activeRef.current) setBusy(false);
    }
  }
  async function preview() {
    if (!detail || busy) return;
    const id = active,
      revision = detail.revision;
    setBusy(true);
    setError("");
    try {
      const value = await request<{ pdf_base64: string }>(
        path + id + "/preview/",
        "POST",
        { expected_revision: revision },
      );
      if (alive.current && id === activeRef.current) {
        const bytes = Uint8Array.from(atob(value.pdf_base64), (c) =>
          c.charCodeAt(0),
        );
        setPdf(
          URL.createObjectURL(new Blob([bytes], { type: "application/pdf" })),
        );
      }
    } catch (e) {
      if (alive.current && id === activeRef.current)
        setError((e as Error).message);
    } finally {
      if (alive.current && id === activeRef.current) setBusy(false);
    }
  }
  const stale = detail?.stale || rows.find((r) => r.id === active)?.stale;
  const allowed =
    !!detail?.can_resolve && detail.status === "pending" && !stale && !busy;
  function label(path: string[]) {
    return path
      .filter((p) => !["items", "source"].includes(p))
      .map(
        (p) =>
          detail?.state.experiments?.[p]?.title ||
          detail?.state.tabs?.[p]?.title ||
          words(p),
      )
      .join(" / ");
  }
  return (
    <>
      {listError && (
        <div className="banner error" role="alert">
          Saved conflict reviews could not be refreshed. {listError}
        </div>
      )}
      {!!rows.length && (
        <section
          className="conflict-inbox card"
          aria-label="Pending content reviews"
        >
          <div className="inline">
            <GitMerge size={18} />
            <strong>Competing changes to review</strong>
            <span className="count">{rows.length}</span>
          </div>
          <p className="muted">
            Each submission is saved. Review it before adding its changes to
            this branch.
          </p>
          {rows.map((row) => (
            <div className="conflict-inbox-row" key={row.id}>
              <span>
                <strong>{commentAuthor(row.incoming_actor)}</strong> ·{" "}
                {row.note}
              </span>
              <button onClick={() => select(row.id)}>
                {row.can_resolve ? "Resolve changes" : "View saved changes"}
              </button>
            </div>
          ))}
        </section>
      )}
      {active && (
        <div className="conflict-overlay">
          <div
            ref={dialog}
            tabIndex={-1}
            className="conflict-dialog"
            role="dialog"
            aria-modal="true"
            aria-label="Resolve competing changes"
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.stopPropagation();
                close();
              }
              if (event.key === "Tab") {
                const focusable = Array.from(
                  dialog.current?.querySelectorAll<HTMLElement>(
                    "button:not(:disabled),input:not(:disabled),textarea:not(:disabled),a[href],summary",
                  ) || [],
                );
                const first = focusable[0],
                  last = focusable.at(-1);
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
              }
            }}
          >
            <header>
              <div>
                <p className="eyebrow">
                  Saved content review · {detail?.branch || branch}
                </p>
                <h2>Resolve competing changes</h2>
              </div>
              <button
                aria-label="Close conflict review"
                disabled={busy}
                onClick={close}
              >
                <X size={18} />
              </button>
            </header>
            {error && (
              <div className="banner error" role="alert">
                {error}
                <button disabled={busy} onClick={() => void reload()}>
                  Reload review
                </button>
              </div>
            )}
            {!detail ? (
              <p>Loading the saved submissions…</p>
            ) : (
              <>
                <p className="muted">
                  Started from commit {detail.base_commit.slice(0, 8)}.
                  Comparing with {detail.target_commit.slice(0, 8)}. Your
                  choices are saved after each step.
                </p>
                {detail.status !== "pending" ? (
                  <div className="banner">
                    <Check size={18} />
                    {detail.status === "resolved"
                      ? "Resolved and committed."
                      : "Review closed; the original submission remains retained."}
                    <button onClick={close}>Close</button>
                  </div>
                ) : (
                  <>
                    {stale && (
                      <div className="banner" role="alert">
                        This branch changed again. Refresh the comparison and
                        review its conflicts before publishing.
                        <button
                          disabled={busy || !detail.can_resolve}
                          onClick={() => void act("refresh")}
                        >
                          Refresh comparison
                        </button>
                      </div>
                    )}
                    {!detail.can_resolve && (
                      <p className="banner">
                        The human branch owner makes the final conflict
                        decisions. You can inspect the saved changes.
                      </p>
                    )}
                    <div className="conflict-progress">
                      <strong>
                        {item
                          ? `Conflict ${index + 1} of ${detail.conflicts.length}`
                          : "Review combined result"}
                      </strong>
                      <span>
                        {detail.remaining} unresolved ·{" "}
                        {detail.conflicts.length - detail.remaining} resolved
                      </span>
                    </div>
                    <progress
                      aria-label="Resolved conflicts"
                      max={Math.max(1, detail.conflicts.length)}
                      value={
                        detail.conflicts.length
                          ? detail.conflicts.length - detail.remaining
                          : 1
                      }
                    />
                    {item ? (
                      <section className="conflict-step" key={item.id}>
                        <h3>{label(item.path)}</h3>
                        {item.resolution && (
                          <p className="live-dot">
                            Saved choice: {item.resolution.choice}. You can
                            change it.
                          </p>
                        )}
                        <details className="conflict-base">
                          <summary>Starting version</summary>
                          <Value
                            value={item.base}
                            missing={item.missing.base}
                          />
                        </details>
                        <div className="conflict-sides">
                          <div className="conflict-side">
                            <h4>Current branch version</h4>
                            <p className="muted">
                              Latest commit by{" "}
                              {commentAuthor(detail.current_actor)}
                            </p>
                            <Value
                              value={item.current}
                              missing={item.missing.current}
                            />
                            <button
                              disabled={!allowed}
                              onClick={() =>
                                void act("resolve", {
                                  conflict_id: item.id,
                                  choice: "current",
                                })
                              }
                            >
                              Keep current and continue <ArrowRight size={14} />
                            </button>
                          </div>
                          <div className="conflict-side">
                            <h4>Incoming version</h4>
                            <p className="muted">
                              Submitted by{" "}
                              {commentAuthor(detail.incoming_actor)}
                            </p>
                            <Value
                              value={item.incoming}
                              missing={item.missing.incoming}
                            />
                            <button
                              disabled={!allowed}
                              onClick={() =>
                                void act("resolve", {
                                  conflict_id: item.id,
                                  choice: "incoming",
                                })
                              }
                            >
                              Use incoming and continue <ArrowRight size={14} />
                            </button>
                          </div>
                        </div>
                        {item.allow_custom && (
                          <details className="conflict-custom">
                            <summary>Edit a combined version</summary>
                            <label>
                              Combined text
                              <textarea
                                aria-label="Combined conflict text"
                                value={custom}
                                disabled={!allowed}
                                onChange={(event) => {
                                  setCustom(event.target.value);
                                  setCustomDirty(true);
                                }}
                              />
                            </label>
                            <button
                              disabled={!allowed}
                              onClick={() =>
                                void act("resolve", {
                                  conflict_id: item.id,
                                  choice: "custom",
                                  value: custom,
                                })
                              }
                            >
                              Save combined text and continue
                            </button>
                          </details>
                        )}
                      </section>
                    ) : (
                      <section className="conflict-result">
                        <h3>{detail.state.title}</h3>
                        <p>
                          Changes to different parts have been combined. Your
                          decisions above determine the conflicting parts.
                        </p>
                        <p>
                          {
                            Object.values(detail.state.experiments).filter(
                              (e) => !e.deleted,
                            ).length
                          }{" "}
                          experiments retained in the result.
                        </p>
                        <details>
                          <summary>Review experiment contents</summary>
                          <Value
                            value={Object.values(
                              detail.state.experiments,
                            ).filter((e) => !e.deleted)}
                          />
                        </details>
                        <details>
                          <summary>Review workspace details</summary>
                          <Value
                            value={Object.fromEntries(
                              Object.entries(detail.state).filter(
                                ([key]) =>
                                  ![
                                    "manuscript",
                                    "artifacts",
                                    "experiments",
                                    "threads",
                                    "synthetic",
                                  ].includes(key),
                              ),
                            )}
                          />
                        </details>
                        {detail.state.manuscript?.source && (
                          <details>
                            <summary>Read final paper source</summary>
                            <pre className="conflict-value">
                              {detail.state.manuscript.source.body}
                            </pre>
                          </details>
                        )}
                        {detail.state.manuscript && (
                          <button
                            disabled={busy || stale || !!detail.remaining}
                            onClick={() => void preview()}
                          >
                            Compile final preview
                          </button>
                        )}
                        {pdf && (
                          <div className="conflict-pdf">{renderPdf(pdf)}</div>
                        )}
                        <label>
                          Commit comment
                          <textarea
                            aria-label="Conflict resolution commit comment"
                            value={note}
                            onChange={(event) => setNote(event.target.value)}
                            disabled={!allowed}
                          />
                        </label>
                        <label className="checkbox-label">
                          <input
                            type="checkbox"
                            checked={confirmed}
                            onChange={(event) =>
                              setConfirmed(event.target.checked)
                            }
                            disabled={!allowed}
                          />
                          I have reviewed the combined result
                        </label>
                        <button
                          className="primary"
                          disabled={
                            !allowed ||
                            !!detail.remaining ||
                            !confirmed ||
                            !note.trim()
                          }
                          onClick={() =>
                            void act("complete", { confirmed: true, note })
                          }
                        >
                          Commit resolved changes
                        </button>
                      </section>
                    )}
                    {!!detail.incoming_files.length && (
                      <details className="conflict-attachments">
                        <summary>
                          Incoming files ({detail.incoming_files.length})
                        </summary>
                        <div className="conflict-file-grid">
                          {detail.incoming_files.map((file) => (
                            <a
                              key={file.sha256}
                              href={
                                "/api/" +
                                path +
                                active +
                                "/artifacts/" +
                                file.sha256 +
                                "/"
                              }
                              target="_blank"
                              rel="noreferrer"
                            >
                              {file.media_type.startsWith("image/") && (
                                <img
                                  src={
                                    "/api/" +
                                    path +
                                    active +
                                    "/artifacts/" +
                                    file.sha256 +
                                    "/"
                                  }
                                  alt={file.name}
                                />
                              )}
                              <span>
                                {file.name === "paper.pdf"
                                  ? "Submitted paper PDF"
                                  : file.name}
                              </span>
                            </a>
                          ))}
                        </div>
                      </details>
                    )}
                    <footer>
                      <button
                        disabled={busy || index === 0}
                        onClick={() => {
                          if (
                            !customDirty ||
                            window.confirm("Leave unsaved combined text?")
                          )
                            setIndex((i) => Math.max(0, i - 1));
                        }}
                      >
                        <ArrowLeft size={14} />
                        Previous conflict
                      </button>
                      <button
                        disabled={busy || index >= detail.conflicts.length}
                        onClick={() => {
                          if (
                            !customDirty ||
                            window.confirm("Leave unsaved combined text?")
                          )
                            setIndex((i) => i + 1);
                        }}
                      >
                        Next / review result <ArrowRight size={14} />
                      </button>
                      <button
                        className="subtle"
                        disabled={busy || !detail.can_resolve}
                        onClick={() => {
                          if (
                            window.confirm(
                              "Close this review without publishing its changes? The saved submission remains retained.",
                            )
                          )
                            void act("discard");
                        }}
                      >
                        Close without publishing
                      </button>
                    </footer>
                  </>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </>
  );
}
