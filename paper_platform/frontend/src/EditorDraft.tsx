import { useEffect, useRef, useState } from "react";
import { Bot, FileDiff, RotateCcw } from "lucide-react";
import { sourceDiff } from "./latexSource";
import {
  draftText,
  getChatDraft,
  mayApplyRemote,
  sameDraftPayload,
  openChat,
  setChatDraft,
  type DraftHandle,
  type DraftPayload,
  type DraftRecord,
  type Request,
} from "./chatState";

export function useEditorDraft(options: {
  paperId: string;
  branch: string;
  base: string;
  kind: "paper" | "experiment";
  target?: string;
  payload: DraftPayload;
  apply: (payload: DraftPayload) => void;
  request?: Request;
  enabled?: boolean;
  blocked?: boolean;
  proposalId?: string;
}) {
  const latest = useRef(options);
  latest.current = options;
  const row = useRef<DraftRecord | null>(null);
  const [record, setRecord] = useState<DraftRecord | null>(null);
  const [incoming, setIncoming] = useState<DraftRecord | null>(null);
  const conflict = useRef<DraftRecord | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [undo, setUndo] = useState<{
    before: DraftPayload;
    after: DraftPayload;
  } | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const alive = useRef(false),
    initializing = useRef<Promise<void>>(Promise.resolve());
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const signature = `${options.paperId}|${options.branch}|${options.base}|${options.kind}|${options.target || ""}|${options.proposalId || ""}`;
  const enabled =
    options.enabled !== false && !!options.request && !!options.base;
  function accept(value: DraftRecord, apply = false) {
    if (!alive.current) return;
    if (apply) {
      const before = structuredClone(latest.current.payload);
      latest.current.apply(value.payload);
      if (value.actor.kind === "agent")
        setUndo({ before, after: value.payload });
    }
    row.current = value;
    setRecord(value);
    setError("");
  }
  function receive(value: DraftRecord) {
    if (
      !alive.current ||
      !row.current ||
      value.revision <= row.current.revision
    )
      return;
    if (mayApplyRemote(latest.current.payload, row.current.payload))
      accept(value, true);
    else {
      conflict.current = value;
      setIncoming(value);
    }
  }
  async function saveCurrent(): Promise<DraftRecord> {
    await initializing.current;
    if (latest.current.blocked)
      throw new Error(
        "Wait for the selected files to finish loading before sending.",
      );
    if (conflict.current)
      throw new Error("Resolve the draft comparison before sending a request.");
    const current = row.current;
    if (!current || current.closed)
      throw new Error("The editor draft is unavailable. Retry saving it.");
    const payload = structuredClone(latest.current.payload);
    if (sameDraftPayload(payload, current.payload)) return current;
    setSaving(true);
    try {
      const result = await latest.current.request!<DraftRecord>(
        `papers/${current.paper_id}/drafts/${current.id}/`,
        "PATCH",
        { expected_revision: current.revision, payload },
        crypto.randomUUID(),
      );
      if (row.current?.id === current.id) accept(result);
      return result;
    } catch (problem) {
      try {
        const remote = await latest.current.request!<DraftRecord>(
          `papers/${current.paper_id}/drafts/${current.id}/`,
        );
        receive(remote);
      } catch {
        /* Keep the original save error and local buffer. */
      }
      if (alive.current) setError((problem as Error).message);
      throw problem;
    } finally {
      if (alive.current) setSaving(false);
    }
  }
  function flush() {
    const next = chain.current.catch(() => {}).then(saveCurrent);
    chain.current = next;
    return next;
  }
  const methods = useRef({ flush });
  methods.current = { flush };
  useEffect(() => {
    if (!enabled) return;
    alive.current = true;
    row.current = null;
    setRecord(null);
    conflict.current = null;
    setIncoming(null);
    setUndo(null);
    let cancelled = false;
    const current = latest.current;
    const handle: DraftHandle = {
      paperId: current.paperId,
      label:
        current.kind === "paper"
          ? "Current paper draft"
          : current.target
            ? "Current experiment draft"
            : "New experiment draft",
      proposalId: current.proposalId,
      flush: () => methods.current.flush(),
    };
    setChatDraft(handle);
    const initial = structuredClone(current.payload);
    initializing.current = (async () => {
      try {
        const query = new URLSearchParams({
          kind: current.kind,
          branch: current.branch,
          base_commit: current.base,
          target: current.target || "",
        });
        const result = await current.request!<{ items: DraftRecord[] }>(
          `papers/${current.paperId}/drafts/?${query}`,
        );
        if (cancelled) return;
        const retained = result.items[0];
        if (retained) {
          row.current = { ...retained, payload: initial, revision: 0 };
          receive(retained);
        } else {
          const created = await current.request!<DraftRecord>(
            `papers/${current.paperId}/drafts/`,
            "POST",
            {
              kind: current.kind,
              branch: current.branch,
              base_commit: current.base,
              target: current.target || "",
              payload: initial,
            },
            crypto.randomUUID(),
          );
          if (!cancelled) accept(created);
        }
      } catch (problem) {
        if (!cancelled) setError((problem as Error).message);
      }
    })();
    let polling = false;
    const timer = setInterval(async () => {
      if (!row.current || row.current.closed || polling) return;
      polling = true;
      try {
        const value = await current.request!<DraftRecord | { unchanged: true }>(
          `papers/${current.paperId}/drafts/${row.current.id}/?after_revision=${row.current.revision}`,
        );
        if (!cancelled && !("unchanged" in value)) receive(value);
      } catch (problem) {
        if (!cancelled)
          setError(
            "Draft synchronization unavailable: " + (problem as Error).message,
          );
      } finally {
        polling = false;
      }
    }, 2000);
    return () => {
      cancelled = true;
      alive.current = false;
      clearInterval(timer);
      if (getChatDraft() === handle) setChatDraft(null);
    };
  }, [signature, enabled, attempt]);
  const content = JSON.stringify(options.payload);
  useEffect(() => {
    if (!enabled || options.blocked || incoming) return;
    const timer = setTimeout(() => {
      void flush().catch(() => {});
    }, 800);
    return () => clearTimeout(timer);
  }, [content, enabled, options.blocked, record?.id, incoming]);
  async function finish() {
    await chain.current.catch(() => {});
    const current = row.current;
    if (!current || current.closed) return;
    try {
      const value = await latest.current.request!<DraftRecord>(
        `papers/${current.paper_id}/drafts/${current.id}/`,
        "PATCH",
        { expected_revision: current.revision, closed: true },
        crypto.randomUUID(),
      );
      accept(value);
    } catch {
      /* Closing the editor still works offline; its retained draft can be recovered. */
    }
  }
  async function prepareCommit() {
    const expected = structuredClone(options.payload);
    const saved = await flush();
    const current = await latest.current.request!<DraftRecord>(
      `papers/${saved.paper_id}/drafts/${saved.id}/`,
    );
    if (current.agent_work_pending)
      throw new Error(
        "Wait for the agent to finish this draft, or cancel its task in chat before saving.",
      );
    if (
      current.revision !== saved.revision ||
      !mayApplyRemote(latest.current.payload, expected)
    ) {
      receive(current);
      throw new Error(
        "The draft changed while preparing to save. Review the latest buffer and try again.",
      );
    }
    return current;
  }
  async function resolve(useRemote: boolean) {
    const remote = conflict.current;
    if (!remote) return;
    conflict.current = null;
    setIncoming(null);
    accept(remote, useRemote);
    if (!useRemote) await flush();
  }
  return {
    record,
    incoming,
    error,
    saving,
    undo,
    showDiff,
    setShowDiff,
    flush,
    prepareCommit,
    finish,
    resolve,
    undoChanges: () => {
      if (undo && mayApplyRemote(latest.current.payload, undo.after)) {
        latest.current.apply(undo.before);
        setUndo(null);
      }
    },
    canUndo: !!undo && mayApplyRemote(options.payload, undo.after),
    retry: () =>
      row.current ? void flush().catch(() => {}) : setAttempt((n) => n + 1),
    current: options.payload,
    enabled,
  };
}

export function EditorDraftStatus({
  draft,
}: {
  draft: ReturnType<typeof useEditorDraft>;
}) {
  if (!draft.enabled) return null;
  const diff = draft.incoming
    ? [draft.current, draft.incoming.payload]
    : draft.undo
      ? [draft.undo.before, draft.undo.after]
      : null;
  return (
    <section className="editor-chat-status" aria-label="Shared editor draft">
      <div className="editor-chat-actions">
        <span role="status">
          {draft.incoming
            ? "New draft changes need your review"
            : draft.saving
              ? "Saving draft…"
              : draft.record
                ? `Draft saved · revision ${draft.record.revision}`
                : "Preparing shared draft…"}
        </span>
        <button type="button" onClick={openChat}>
          <Bot size={15} /> Ask agent about this draft
        </button>
        {diff && (
          <button
            type="button"
            onClick={() => draft.setShowDiff(!draft.showDiff)}
          >
            <FileDiff size={15} />
            {draft.showDiff ? "Hide changes" : "View agent changes"}
          </button>
        )}
        {draft.undo && (
          <button
            type="button"
            disabled={!draft.canUndo}
            onClick={draft.undoChanges}
          >
            <RotateCcw size={15} /> Undo agent changes
          </button>
        )}
      </div>
      {draft.error && (
        <p className="error" role="alert">
          {draft.error}{" "}
          <button type="button" onClick={draft.retry}>
            Retry draft save
          </button>
        </p>
      )}
      {draft.incoming && (
        <div className="banner" role="alert">
          Your editor has newer local edits. Compare before replacing either
          version.
          <button
            type="button"
            onClick={() => void draft.resolve(false).catch(() => {})}
          >
            Keep my edits
          </button>
          <button type="button" onClick={() => void draft.resolve(true)}>
            Use incoming draft
          </button>
        </div>
      )}
      {draft.showDiff && diff && (
        <pre className="chat-draft-diff">
          {sourceDiff(
            { format: "markdown", title: "Draft", body: draftText(diff[0]) },
            { format: "markdown", title: "Draft", body: draftText(diff[1]) },
          ).map((line, index) => (
            <span className={`diff-${line.kind}`} key={index}>
              {line.text}
              {"\n"}
            </span>
          ))}
        </pre>
      )}
    </section>
  );
}
