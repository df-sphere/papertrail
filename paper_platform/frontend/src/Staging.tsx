import { SourceEditor } from "./SourceEditor";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { X, Layers, Plus, RefreshCw } from "lucide-react";
import { ExperimentForm, ExperimentCard } from "./Research";
import { SectionForm } from "./Sections";
import { ArtifactContext } from "./ArtifactContext";
import { BranchSync } from "./Repositories";
import { commentAuthor, type CommentActor } from "./comments";
import { orderedTabs, type Experiment, type SectionTab } from "./sections";
import { toLatex, type Source } from "./latexSource";
import type { Request } from "./AgentPermissions";
import type { Branch } from "./Review";
import { stagingRead, stagingRequest } from "./stagingRequests";
import { reviewFeedback } from "./stagingReview";
import { EditorDraftStatus, useEditorDraft } from "./EditorDraft";
import { setChatProposal } from "./chatState";
import { PaperComparison } from "./PaperComparison";

type Manuscript = { sha256?: string; name?: string; source?: Source } | null;
type Workspace = {
  title: string;
  description: string;
  manuscript: Manuscript;
  experiments: Record<string, Experiment>;
  tabs: Record<string, SectionTab>;
};
type Conflict = {
  id: string;
  path: string[];
  current: unknown;
  incoming: unknown;
  allow_custom: boolean;
  resolution: { choice: string; value?: string } | null;
  base?: unknown;
  root_required?: boolean;
  can_resolve?: boolean;
  paper_repair?: boolean;
};
type Proposal = {
  id: string;
  paper_id: string;
  title: string;
  paper_title?: string;
  branch: string;
  merge_source_branch?: string;
  merge_source_commit?: string;
  revision: number;
  base_commit: string;
  target_commit: string;
  result_commit: string;
  review_url: string;
  actor: CommentActor;
  status: string;
  stale: boolean;
  can_edit: boolean;
  can_approve: boolean;
  can_delete?: boolean;
  historical?: boolean;
  state: Workspace;
  draft_state: Workspace;
  before_manuscript: Manuscript;
  base_manuscript: Manuscript;
  remaining: number;
  conflicts: Conflict[];
  diff: { path: string; patch: string; truncated: boolean }[];
  changes: {
    paper: boolean;
    tabs: Record<string, { kind: string; title: string }>;
    experiments: Record<string, { kind: string; title: string }>;
  };
  revisions: { revision: number; action: string; actor: CommentActor }[];
  comments: {
    id: string;
    revision: number;
    actor: CommentActor;
    body: string;
    created_at: string;
  }[];
  runs: {
    id: string;
    title: string;
    status: string;
    command: string;
    environment: string;
    parameters: string;
    job_id: string;
    location: string;
    summary: string;
  }[];
};
type Props = {
  request: Request;
  paperId: string;
  branch: string;
  branches: Branch[];
  mergeRequested?: number;
  blocked: boolean;
  autoCompile: boolean;
  setAutoCompile: (value: boolean) => void;
  preferenceSaving: boolean;
  renderPdf: (url: string) => ReactNode;
  pageCount: (url: string) => Promise<number>;
  published: (paper: string, branch: string) => Promise<void>;
};
const openStates = new Set(["draft", "ready", "changes_requested"]);
const labels: Record<string, string> = {
  draft: "Draft",
  ready: "Ready for review",
  changes_requested: "Changes requested",
  closed: "Closed",
  published: "Published",
};
function pdfURL(value: string) {
  return URL.createObjectURL(
    new Blob([Uint8Array.from(atob(value), (c) => c.charCodeAt(0))], {
      type: "application/pdf",
    }),
  );
}
function initialLink() {
  const params = new URLSearchParams(window.location.search);
  const uuid =
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  return uuid.test(params.get("paper") || "") &&
    uuid.test(params.get("staging") || "")
    ? { paper: params.get("paper")!, id: params.get("staging")! }
    : null;
}
export function StagingTools(props: Props) {
  const { request, paperId, branch, branches, blocked, renderPdf } = props;
  const [link, setLink] = useState(initialLink),
    [open, setOpen] = useState(() => !!initialLink());
  const [items, setItems] = useState<Proposal[]>([]),
    [row, setRow] = useState<Proposal | null>(null);
  const [mine, setMine] = useState(true),
    [closed, setClosed] = useState(false);
  const [mergeMode, setMergeMode] = useState(false),
    [sourceBranch, setSourceBranch] = useState(""),
    [selectedConflict, setSelectedConflict] = useState("");
  const [fullPreview, setFullPreview] = useState(false);
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [form, setForm] = useState("");
  const [errorLocation, setErrorLocation] = useState<"top" | "validation">(
    "top",
  );
  const [loading, setLoading] = useState(false),
    [loadError, setLoadError] = useState(""),
    [retryingLoad, setRetryingLoad] = useState(false),
    [reloadVersion, setReloadVersion] = useState(0);
  const [validating, setValidating] = useState(false),
    [copied, setCopied] = useState(false);
  const [note, setNote] = useState(""),
    [confirmed, setConfirmed] = useState(false);
  const [comment, setComment] = useState(""),
    [newTitle, setNewTitle] = useState(""),
    [newBranch, setNewBranch] = useState(branch);
  const dialog = useRef<HTMLDialogElement>(null),
    acting = useRef(false),
    retry = useRef<{ body: string; key: string } | null>(null);
  const commentBox = useRef<HTMLTextAreaElement>(null);
  const feedbackBox = useRef<HTMLDivElement>(null),
    errorBox = useRef<HTMLDivElement>(null);
  const validationErrorBox = useRef<HTMLDivElement>(null),
    validationArea = useRef<HTMLDivElement>(null);
  const creationRetry = useRef<{
    signature: string;
    key: string;
    body: {
      title: string;
      branch: string;
      expected_head: string;
      review_first: boolean;
      merge_source_branch?: string;
      expected_source?: string;
    };
  } | null>(null);
  const endpoint = row ? `papers/${row.paper_id}/staging/${row.id}/` : "";
  function timedRequest<T>(
    path: string,
    method = "GET",
    body?: unknown,
    key?: string,
  ) {
    return stagingRequest((signal) =>
      request<T>(path, method, body, key, { signal }),
    );
  }
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  useEffect(() => {
    setChatProposal(
      open && row
        ? {
            paperId: row.paper_id,
            id: row.id,
            branch: row.branch,
            base: row.base_commit,
            title: row.title,
          }
        : null,
    );
    return () => setChatProposal(null);
  }, [open, row?.id, row?.base_commit]);
  useEffect(() => {
    if (!open || !link || !row || form || busy || loading) return;
    let active = true,
      pending = false;
    const timer = setInterval(async () => {
      if (pending) return;
      pending = true;
      try {
        const updated = await timedRequest<Proposal>(
          `papers/${link.paper}/staging/${link.id}/`,
        );
        if (active && !acting.current)
          setRow((previous) =>
            previous?.id === updated.id &&
            (previous.revision !== updated.revision ||
              previous.status !== updated.status)
              ? updated
              : previous,
          );
      } catch {
        /* Existing review stays visible; explicit refresh reports failures. */
      } finally {
        pending = false;
      }
    }, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [open, link?.id, row?.id, form, busy, loading]);
  useEffect(() => {
    const owned = branches.filter(
      (item) => !item.review && (mergeMode || item.can_edit),
    );
    setNewBranch((current) =>
      owned.some((item) => item.name === current)
        ? current
        : owned.find((item) => item.name === branch)?.name ||
          owned[0]?.name ||
          "",
    );
  }, [branch, branches, mergeMode]);
  useEffect(() => {
    if (!props.mergeRequested) return;
    choose(null);
    setMergeMode(true);
    setItems([]);
    setNewTitle("");
    setNewBranch("master");
    setSourceBranch(
      branch !== "master" && !branch.startsWith("review/")
        ? branch
        : branches.find((b) => !b.review && b.name !== "master")?.name || "",
    );
    setOpen(true);
  }, [props.mergeRequested]);
  useEffect(() => {
    setConfirmed(false);
    setCopied(false);
  }, [row?.id, row?.revision]);
  useEffect(() => {
    if (!error) return;
    if (errorLocation === "validation" && validationErrorBox.current) {
      validationErrorBox.current.focus({ preventScroll: true });
      validationArea.current?.scrollIntoView({ block: "nearest" });
    } else errorBox.current?.focus();
  }, [error, errorLocation]);
  function choose(
    value: { paper: string; id: string } | null,
    created?: Proposal,
  ) {
    setRow(created || null);
    setLink(value);
    setForm("");
    setError("");
    setErrorLocation("top");
    setLoadError("");
    setLoading(false);
    setReloadVersion(0);
    setNote("");
    setComment("");
    setSelectedConflict("");
    setFullPreview(false);
    if (created) setMergeMode(!!created.merge_source_branch);
    const url = new URL(window.location.href);
    if (value) {
      url.searchParams.delete("conflict");
      url.searchParams.set("paper", value.paper);
      url.searchParams.set("staging", value.id);
    } else {
      url.searchParams.delete("staging");
      if (!url.searchParams.has("conflict")) url.searchParams.delete("paper");
    }
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  }
  async function refresh() {
    setReloadVersion((value) => value + 1);
  }
  useEffect(() => {
    if (!open) return;
    // Creation already returned the complete draft. Show it immediately rather
    // than discarding it and waiting for an unnecessary second request.
    if (
      link &&
      row?.id === link.id &&
      row.paper_id === link.paper &&
      reloadVersion === 0
    )
      return;
    let active = true;
    const controller = new AbortController();
    setLoadError("");
    setLoading(true);
    setRetryingLoad(false);
    const read = <T,>(path: string) =>
      stagingRead(
        (signal) => request<T>(path, "GET", undefined, undefined, { signal }),
        {
          signal: controller.signal,
          label: link
            ? "saved review"
            : mergeMode
              ? "merge review list"
              : "draft list",
          onRetry: () => {
            if (active) setRetryingLoad(true);
          },
        },
      );
    const fetch = link
      ? read<Proposal>(`papers/${link.paper}/staging/${link.id}/`).then(
          (value) => {
            if (active) {
              setRow(value);
              setMergeMode(!!value.merge_source_branch);
            }
          },
        )
      : read<{ items: Proposal[] }>(
          `staging/?mine=${mine ? 1 : 0}&closed=${closed ? 1 : 0}&kind=${mergeMode ? "merge" : "content"}`,
        ).then((value) => {
          if (active) setItems(value.items);
        });
    void fetch
      .catch((e) => {
        if (active) setLoadError(e.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [open, link, mine, closed, reloadVersion, mergeMode]);
  async function act(
    fn: () => Promise<void>,
    location: "top" | "validation" = "top",
  ) {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    setError("");
    setErrorLocation(location);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
      throw e;
    } finally {
      acting.current = false;
      setBusy(false);
    }
  }
  function run(
    fn: () => Promise<void>,
    location: "top" | "validation" = "top",
  ) {
    void act(fn, location).catch(() => {});
  }
  function deleteDraft(item: Proposal) {
    if (
      !window.confirm(
        `Delete saved draft “${item.title}”? It will be removed from saved drafts and chat links. Its review history is retained; paper commits are not changed.`,
      )
    )
      return;
    run(async () => {
      const signature = `delete:${item.paper_id}:${item.id}:${item.revision}`;
      if (retry.current?.body !== signature)
        retry.current = { body: signature, key: crypto.randomUUID() };
      await request(
        `papers/${item.paper_id}/staging/${item.id}/`,
        "DELETE",
        {
          expected_revision: item.revision,
          confirmed: true,
        },
        retry.current.key,
      );
      retry.current = null;
      setItems((current) => current.filter((draft) => draft.id !== item.id));
      if (row?.id === item.id) choose(null);
    });
  }
  async function action(name: string, extra: Record<string, unknown> = {}) {
    if (!row) throw new Error("Reload this proposal first.");
    const body = { action: name, expected_revision: row.revision, ...extra },
      signature = endpoint + JSON.stringify(body);
    if (retry.current?.body !== signature)
      retry.current = { body: signature, key: crypto.randomUUID() };
    const value = await request<Proposal>(
      endpoint,
      "POST",
      body,
      retry.current.key,
    );
    retry.current = null;
    setRow(value);
    if (name === "resolve" || name === "refresh")
      setSelectedConflict(
        value.conflicts.find((c) => !c.resolution && c.can_resolve !== false)
          ?.id ||
          value.conflicts.find((c) => !c.resolution)?.id ||
          "",
      );
    setForm("");
    if (value.status === "published") {
      if (!value.merge_source_branch) {
        setOpen(false);
        choose(null);
      }
      await props.published(value.paper_id, value.branch);
    }
  }
  const editable =
    !!row?.can_edit &&
    !row.historical &&
    !loading &&
    !loadError &&
    openStates.has(row.status);
  const sections = row ? orderedTabs(row.state.tabs) : [];
  const showWorkspace = fullPreview || !!row?.merge_source_branch;
  const visibleSections = sections.filter(
    (section) => showWorkspace || row?.changes.tabs[section.id],
  );
  const experiments = row
    ? Object.values(row.state.experiments).filter(
        (experiment) => !experiment.deleted,
      )
    : [];
  const visibleExperiments = experiments.filter(
    (experiment) => showWorkspace || row?.changes.experiments[experiment.id],
  );
  const existingExperiments = row
    ? Object.values(row.draft_state.experiments).filter(
        (experiment) => !experiment.deleted,
      )
    : [];
  const existingSections = row ? orderedTabs(row.draft_state.tabs) : [];
  const visibleItems = items.filter(
    (item) => !!item.merge_source_branch === mergeMode,
  );
  const reviewingMerge = row ? !!row.merge_source_branch : mergeMode;
  const conflict =
    row?.conflicts.find((c) => c.id === selectedConflict) ||
    row?.conflicts.find((c) => !c.resolution && c.can_resolve !== false) ||
    row?.conflicts.find((c) => !c.resolution) ||
    row?.conflicts[0];
  const conflictIndex =
    row?.conflicts.findIndex((c) => c.id === conflict?.id) ?? -1;
  const canChoose =
    !loading && !loadError && (conflict?.can_resolve ?? editable);
  const feedback = row ? reviewFeedback(row) : null;
  async function validate() {
    setValidating(true);
    try {
      await action("submit");
      requestAnimationFrame(() => feedbackBox.current?.focus());
    } finally {
      setValidating(false);
    }
  }
  const feedbackPanel = feedback && (
    <div
      className="staging-feedback"
      role="status"
      aria-live="polite"
      aria-atomic="true"
      tabIndex={-1}
      ref={feedbackBox}
    >
      <strong>
        {validating ? "Validating paper and experiments…" : feedback.title}
      </strong>
      <p>
        {validating
          ? "Checking the combined manuscript and evidence. The branch will change only after final approval."
          : feedback.detail}
      </p>
      {!validating && feedback.waiting && (
        <div className="inline">
          <a href={row!.review_url}>Review link</a>
          <button
            disabled={busy}
            onClick={() =>
              run(async () => {
                await navigator.clipboard.writeText(
                  new URL(row!.review_url, window.location.origin).href,
                );
                setCopied(true);
              })
            }
          >
            {copied ? "Review link copied" : "Copy review link"}
          </button>
        </div>
      )}
    </div>
  );
  return (
    <>
      <button
        aria-label="Tools · Agent staging"
        disabled={blocked}
        onClick={() => {
          choose(null);
          setMergeMode(false);
          setItems([]);
          setNewTitle("");
          setOpen(true);
        }}
      >
        <Layers size={16} /> Staging
      </button>
      <dialog
        ref={dialog}
        className="staging-dialog"
        aria-label={
          reviewingMerge ? "Branch merge workspace" : "Staging workspace"
        }
        onCancel={(e) => {
          if (busy || form) e.preventDefault();
          else {
            setOpen(false);
            choose(null);
          }
        }}
      >
        <header className="section-heading">
          <div>
            <p className="eyebrow">
              {reviewingMerge
                ? "BRANCH MERGE REVIEW"
                : "STAGING · SAVED DRAFTS"}
            </p>
            <h2>
              {row?.title || (mergeMode ? "Merge branches" : "Staging drafts")}
            </h2>
          </div>
          <button
            aria-label={
              reviewingMerge ? "Close merge workspace" : "Close staging"
            }
            disabled={busy || !!form}
            onClick={() => {
              setOpen(false);
              choose(null);
            }}
          >
            <X size={18} />
          </button>
        </header>
        {error && (
          <div
            className="banner error"
            role={errorLocation === "validation" ? undefined : "alert"}
            tabIndex={-1}
            ref={errorBox}
          >
            {error}{" "}
            {!form && (
              <button disabled={busy} onClick={() => run(refresh)}>
                Reload
              </button>
            )}
          </div>
        )}
        {busy && <p role="status">Working…</p>}
        {loading && (
          <p role="status">
            {retryingLoad
              ? "Loading is taking longer than usual. Retrying…"
              : link
                ? "Loading saved review…"
                : mergeMode
                  ? "Loading merge reviews…"
                  : "Loading drafts…"}
          </p>
        )}
        {loadError && (
          <div className="banner error" role="alert">
            {loadError}{" "}
            <button disabled={busy || !!form} onClick={() => void refresh()}>
              Retry loading
            </button>
          </div>
        )}
        {!link && (
          <>
            <p>
              {mergeMode
                ? "Merge committed changes from a source branch into a destination branch. Saved drafts are not included. The destination owner approves the merge; root approves merges into master."
                : "Create a draft, save changes and return later. Approve and commit publishes the reviewed paper, experiments and sections together to the selected branch."}{" "}
              All paper participants can view and comment.
            </p>
            <div className="inline">
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={mine}
                  onChange={(e) => setMine(e.target.checked)}
                />
                {mergeMode ? "My merge reviews" : "My drafts"}
              </label>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={closed}
                  onChange={(e) => setClosed(e.target.checked)}
                />
                Include published and closed
              </label>
              <button disabled={busy} onClick={() => run(refresh)}>
                <RefreshCw size={15} />
                Refresh
              </button>
            </div>
            {paperId && (
              <form
                className="staging-create"
                onSubmit={(e) => {
                  e.preventDefault();
                  run(async () => {
                    const signature = JSON.stringify({
                      paperId,
                      branch: newBranch,
                      title: newTitle,
                      mergeMode,
                      sourceBranch,
                    });
                    if (creationRetry.current?.signature !== signature) {
                      const [current, incoming] = await Promise.all([
                        timedRequest<{ id: string }>(
                          `papers/${paperId}/?branch=${encodeURIComponent(newBranch)}`,
                        ),
                        mergeMode
                          ? timedRequest<{ id: string }>(
                              `papers/${paperId}/?branch=${encodeURIComponent(sourceBranch)}`,
                            )
                          : Promise.resolve(null),
                      ]);
                      creationRetry.current = {
                        signature,
                        key: crypto.randomUUID(),
                        body: {
                          title:
                            newTitle ||
                            `Merge ${sourceBranch} into ${newBranch}`,
                          branch: newBranch,
                          expected_head: current.id,
                          review_first: true,
                          ...(incoming
                            ? {
                                merge_source_branch: sourceBranch,
                                expected_source: incoming.id,
                              }
                            : {}),
                        },
                      };
                    }
                    let value: Proposal;
                    try {
                      value = await timedRequest<Proposal>(
                        `papers/${paperId}/staging/`,
                        "POST",
                        creationRetry.current.body,
                        creationRetry.current.key,
                      );
                    } catch (error) {
                      const status = (error as { status?: number }).status;
                      // An explicit rejection (e.g. a changed branch head) did
                      // not create a draft; allow the next attempt to refresh.
                      if (status && status >= 400 && status < 500)
                        creationRetry.current = null;
                      throw error;
                    }
                    creationRetry.current = null;
                    choose({ paper: value.paper_id, id: value.id }, value);
                    setNewTitle("");
                  });
                }}
              >
                <label>
                  {mergeMode ? "Merge review title" : "Draft title"}
                  <input
                    required={!mergeMode}
                    maxLength={240}
                    value={newTitle}
                    onChange={(e) => setNewTitle(e.target.value)}
                  />
                </label>
                {mergeMode && (
                  <label>
                    Source branch
                    <select
                      aria-label="Source branch"
                      value={sourceBranch}
                      onChange={(e) => setSourceBranch(e.target.value)}
                    >
                      <option value="" disabled>
                        Choose source
                      </option>
                      {branches
                        .filter((b) => !b.review)
                        .map((b) => (
                          <option key={b.name}>{b.name}</option>
                        ))}
                    </select>
                  </label>
                )}
                <label>
                  {mergeMode ? "Destination branch" : "Branch"}
                  <select
                    aria-label={mergeMode ? "Destination branch" : "Branch"}
                    value={newBranch}
                    onChange={(e) => setNewBranch(e.target.value)}
                  >
                    {branches
                      .filter((b) => !b.review && (mergeMode || b.can_edit))
                      .map((b) => (
                        <option key={b.name}>{b.name}</option>
                      ))}
                  </select>
                </label>
                <button
                  disabled={
                    busy ||
                    !branches.some(
                      (b) =>
                        b.name === newBranch &&
                        !b.review &&
                        (mergeMode || b.can_edit),
                    ) ||
                    (mergeMode && (!sourceBranch || sourceBranch === newBranch))
                  }
                >
                  <Plus size={15} />
                  {mergeMode ? "Start merge review" : "New draft"}
                </button>
              </form>
            )}
            <h3>{mergeMode ? "Saved merge reviews" : "Saved drafts"}</h3>
            {!visibleItems.length && !loading && !loadError && !busy && (
              <p className="empty">
                {mergeMode
                  ? "No merge reviews in this view."
                  : "No drafts in this view."}
              </p>
            )}
            {visibleItems.map((item) => (
              <article className="card staging-item" key={item.id}>
                <div>
                  <h3>{item.title}</h3>
                  <p>
                    {item.paper_title} ·{" "}
                    <code>
                      {item.merge_source_branch
                        ? `${item.merge_source_branch} → `
                        : ""}
                      {item.branch}
                    </code>
                  </p>
                  <small>
                    {commentAuthor(item.actor)} ·{" "}
                    {item.stale ? "Needs update" : labels[item.status]} ·
                    Revision {item.revision}
                  </small>
                </div>
                <div className="inline">
                  <button
                    disabled={busy}
                    onClick={() =>
                      choose({ paper: item.paper_id, id: item.id })
                    }
                  >
                    {mergeMode ? "Open merge review" : "Open draft"}
                  </button>
                  {item.can_delete && (
                    <button
                      disabled={busy}
                      onClick={() => deleteDraft(item)}
                      aria-label={`Delete draft: ${item.title}`}
                    >
                      Delete draft
                    </button>
                  )}
                </div>
              </article>
            ))}
          </>
        )}
        {row && (
          <ArtifactContext.Provider
            value={{
              base: `/api/${endpoint}artifacts/`,
              revision: row.revision,
            }}
          >
            <div className="inline">
              <button disabled={busy || !!form} onClick={() => choose(null)}>
                {row.merge_source_branch
                  ? "Saved merge reviews"
                  : "Saved drafts"}
              </button>
              <a href={row.review_url}>Review link</a>
              {row.can_delete && (
                <button
                  disabled={busy || !!form || loading}
                  onClick={() => deleteDraft(row)}
                >
                  Delete draft
                </button>
              )}
              <code>{row.branch}</code>
              {row.merge_source_branch && (
                <span>
                  Merge from <code>{row.merge_source_branch}</code> · source{" "}
                  <code>{row.merge_source_commit?.slice(0, 8)}</code>
                </span>
              )}
              <span className="tag">
                {row.historical ? "Historical revision" : labels[row.status]} ·{" "}
                {row.revision}
              </span>
            </div>
            <p>
              Proposed by {commentAuthor(row.actor)}. Based on{" "}
              <code>{row.base_commit.slice(0, 8)}</code>; comparing with{" "}
              <code>{row.target_commit.slice(0, 8)}</code>.
            </p>
            {!row.merge_source_branch && openStates.has(row.status) && (
              <p className="staging-save-note">
                Saved draft · Changes stay here until you approve and commit to{" "}
                <strong>{row.branch}</strong>. You can close this window and
                reopen the draft from Staging.
              </p>
            )}
            {feedback &&
              !form &&
              (editable ? (
                <div className="inline">
                  <span>{feedback.title}</span>
                  <button
                    disabled={busy}
                    onClick={() => feedbackBox.current?.focus()}
                  >
                    View next step
                  </button>
                </div>
              ) : (
                feedbackPanel
              ))}
            {row.result_commit && (
              <ProposalSync
                request={request}
                paper={row.paper_id}
                branch={row.branch}
              />
            )}
            {row.result_commit && (
              <p role="status">
                Published in commit <code>{row.result_commit}</code>.
              </p>
            )}
            {!form && (
              <div className="inline">
                <label>
                  {row.merge_source_branch
                    ? "Review revision"
                    : "Draft revision"}
                  <select
                    aria-label={
                      row.merge_source_branch
                        ? "Review revision"
                        : "Draft revision"
                    }
                    disabled={busy || loading}
                    value={row.historical ? row.revision : "latest"}
                    onChange={(e) =>
                      run(async () => {
                        setRow(
                          await request<Proposal>(
                            endpoint +
                              (e.target.value === "latest"
                                ? ""
                                : `?revision=${e.target.value}`),
                          ),
                        );
                      })
                    }
                  >
                    <option value="latest">Latest</option>
                    {row.revisions.map((r) => (
                      <option value={r.revision} key={r.revision}>
                        {r.revision} · {r.action} · {commentAuthor(r.actor)}
                      </option>
                    ))}
                  </select>
                </label>
                <button disabled={busy} onClick={() => run(refresh)}>
                  Reload latest
                </button>
              </div>
            )}
            {row.stale && (
              <div className="banner">
                A branch has advanced. Refresh the comparison and review the
                combined result before publication.
                {editable && (
                  <button
                    disabled={busy || !!form}
                    onClick={() => run(() => action("refresh"))}
                  >
                    Refresh comparison
                  </button>
                )}
              </div>
            )}
            {conflict && !form && (
              <section className="card">
                <h3>Resolve conflict · {row.remaining} remaining</h3>
                <div className="inline">
                  <button
                    disabled={busy || conflictIndex <= 0}
                    onClick={() =>
                      setSelectedConflict(row.conflicts[conflictIndex - 1].id)
                    }
                  >
                    Previous conflict
                  </button>
                  <span>
                    Conflict {conflictIndex + 1} of {row.conflicts.length}
                    {conflict.resolution ? " · Decision saved" : ""}
                  </span>
                  <button
                    disabled={busy || conflictIndex >= row.conflicts.length - 1}
                    onClick={() =>
                      setSelectedConflict(row.conflicts[conflictIndex + 1].id)
                    }
                  >
                    Next conflict
                  </button>
                </div>
                <p>{conflict.path.join(" / ")}</p>
                {conflict.root_required && (
                  <p className="banner">
                    Root review is required for removal or restoration of an
                    experiment.
                  </p>
                )}
                <details>
                  <summary>Common starting version</summary>
                  <pre>
                    {typeof conflict.base === "string"
                      ? conflict.base
                      : JSON.stringify(conflict.base, null, 2)}
                  </pre>
                </details>
                <div className="staging-columns">
                  <div>
                    <h4>
                      {conflict.paper_repair
                        ? "Updated combined paper"
                        : row.merge_source_branch
                          ? `Destination: ${row.branch}`
                          : "Current branch"}
                    </h4>
                    <pre>
                      {typeof conflict.current === "string"
                        ? conflict.current
                        : JSON.stringify(conflict.current, null, 2)}
                    </pre>
                    <button
                      disabled={
                        !canChoose ||
                        busy ||
                        row.stale ||
                        row.historical ||
                        !openStates.has(row.status)
                      }
                      onClick={() =>
                        run(() =>
                          action("resolve", {
                            conflict_id: conflict.id,
                            choice: "current",
                          }),
                        )
                      }
                    >
                      {conflict.paper_repair
                        ? "Keep updated paper"
                        : row.merge_source_branch
                          ? "Keep destination"
                          : "Keep current"}
                    </button>
                  </div>
                  <div>
                    <h4>
                      {conflict.paper_repair
                        ? "Saved paper correction"
                        : row.merge_source_branch
                          ? `Source: ${row.merge_source_branch}`
                          : "Proposed changes"}
                    </h4>
                    <pre>
                      {typeof conflict.incoming === "string"
                        ? conflict.incoming
                        : JSON.stringify(conflict.incoming, null, 2)}
                    </pre>
                    <button
                      disabled={
                        !canChoose ||
                        busy ||
                        row.stale ||
                        row.historical ||
                        !openStates.has(row.status)
                      }
                      onClick={() =>
                        run(() =>
                          action("resolve", {
                            conflict_id: conflict.id,
                            choice: "incoming",
                          }),
                        )
                      }
                    >
                      {conflict.paper_repair
                        ? "Keep correction"
                        : row.merge_source_branch
                          ? "Use source"
                          : "Keep proposed"}
                    </button>
                  </div>
                </div>
                {conflict.allow_custom && (
                  <form
                    key={conflict.id + ":" + row.revision}
                    onSubmit={(e) => {
                      e.preventDefault();
                      const value = new FormData(e.currentTarget).get("value");
                      run(() =>
                        action("resolve", {
                          conflict_id: conflict.id,
                          choice: "custom",
                          value,
                        }),
                      );
                    }}
                  >
                    <label>
                      Combined text
                      <textarea
                        name="value"
                        aria-label="Combined text"
                        defaultValue={String(
                          conflict.resolution?.choice === "custom"
                            ? conflict.resolution.value
                            : conflict.incoming || "",
                        )}
                      />
                    </label>
                    <button
                      disabled={
                        !canChoose ||
                        busy ||
                        row.stale ||
                        row.historical ||
                        !openStates.has(row.status)
                      }
                    >
                      Use combined text
                    </button>
                  </form>
                )}
              </section>
            )}
            {editable && !row.merge_source_branch && !form && (
              <div className="editor-actions">
                <button disabled={busy} onClick={() => setForm("paper")}>
                  Edit staged paper
                </button>
                <button
                  disabled={busy}
                  onClick={() => setForm("experiment:new")}
                >
                  Add experiment
                </button>
                <button
                  disabled={busy || !existingExperiments.length}
                  onClick={() => setForm("pick-experiment")}
                >
                  Edit existing experiment
                </button>
                <button disabled={busy} onClick={() => setForm("section:new")}>
                  Add section
                </button>
                <button
                  disabled={busy || !existingSections.length}
                  onClick={() => setForm("pick-section")}
                >
                  Edit existing section
                </button>
              </div>
            )}
            {(form === "pick-experiment" || form === "pick-section") && (
              <form
                className="card staging-picker"
                onSubmit={(event) => {
                  event.preventDefault();
                  const id = new FormData(event.currentTarget).get("id");
                  if (id)
                    setForm(
                      (form === "pick-experiment"
                        ? "experiment:"
                        : "section:") + id,
                    );
                }}
              >
                <label>
                  {form === "pick-experiment"
                    ? "Existing experiment"
                    : "Existing section"}
                  <select
                    name="id"
                    aria-label={
                      form === "pick-experiment"
                        ? "Existing experiment"
                        : "Existing section"
                    }
                    required
                    defaultValue=""
                  >
                    <option value="" disabled>
                      Choose an item to edit
                    </option>
                    {(form === "pick-experiment"
                      ? existingExperiments
                      : existingSections
                    ).map((item) => (
                      <option value={item.id} key={item.id}>
                        {item.title}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="inline">
                  <button type="button" onClick={() => setForm("")}>
                    Cancel
                  </button>
                  <button type="submit">
                    {form === "pick-experiment"
                      ? "Edit selected experiment"
                      : "Edit selected section"}
                  </button>
                </div>
                <p>
                  Saving adds your edits to this draft. The branch changes only
                  after approval and commit.
                </p>
              </form>
            )}
            {form === "paper" && (
              <StagedPaper
                key={row.id}
                row={row}
                request={request}
                renderPdf={renderPdf}
                autoCompile={props.autoCompile}
                setAutoCompile={props.setAutoCompile}
                preferenceSaving={props.preferenceSaving}
                close={() => setForm("")}
                save={(source, revision) =>
                  act(() =>
                    row.merge_source_branch
                      ? action("edit_paper", {
                          document: source,
                          expected_revision: revision,
                        })
                      : action("save", {
                          expected_revision: revision,
                          commands: [{ type: "paper", document: source }],
                        }),
                  )
                }
              />
            )}
            {form.startsWith("experiment:") && (
              <ExperimentForm
                staging
                key={form}
                paperId={row.paper_id}
                request={request}
                branch={row.branch}
                draftBase={row.base_commit}
                proposalId={row.id}
                experiment={row.draft_state.experiments[form.slice(11)]}
                tabs={orderedTabs(row.draft_state.tabs)}
                base={String(row.revision)}
                close={() => setForm("")}
                save={async (command, _note, base, uploads) => {
                  if (base !== String(row.revision))
                    throw new Error("The proposal changed. Reopen the editor.");
                  await act(() =>
                    action("save", {
                      commands: [{ ...command, uploads: uploads || [] }],
                    }),
                  );
                }}
              />
            )}
            {form.startsWith("section:") && (
              <SectionForm
                staging
                key={form}
                tab={row.draft_state.tabs[form.slice(8)]}
                base={row.base_commit}
                paperId={row.paper_id}
                manuscript={row.base_manuscript?.sha256}
                pageCount={props.pageCount}
                close={() => setForm("")}
                save={async (command) => {
                  await act(() => action("save", { commands: [command] }));
                }}
              />
            )}
            {!form && (
              <>
                {!row.merge_source_branch && (
                  <section
                    className="card staging-view"
                    aria-label="Draft preview options"
                  >
                    <div className="inline">
                      <button
                        aria-pressed={!fullPreview}
                        onClick={() => setFullPreview(false)}
                      >
                        Changes in this draft
                      </button>
                      <button
                        aria-pressed={fullPreview}
                        onClick={() => setFullPreview(true)}
                      >
                        Full workspace preview
                      </button>
                    </div>
                    <p>
                      {fullPreview
                        ? "Preview the workspace after committing, including existing paper content, experiments and sections."
                        : "Only proposed changes are shown below. Existing content stays on the branch unless you edit it here."}
                    </p>
                    {!row.changes.paper &&
                      !Object.keys(row.changes.tabs).length &&
                      !Object.keys(row.changes.experiments).length &&
                      !row.diff.length && (
                        <p className="empty">
                          No changes in this draft yet. Add an experiment or
                          edit existing content to begin.
                        </p>
                      )}
                  </section>
                )}
                <section className="card">
                  <h3>Paper and workspace diff</h3>
                  {row.diff.length ? (
                    row.diff.map((d) => (
                      <details
                        key={d.path}
                        open={row.changes.paper || d.path !== "workspace.json"}
                      >
                        <summary>
                          {d.path}
                          {d.truncated ? " (truncated)" : ""}
                        </summary>
                        <pre className="staging-diff">{d.patch}</pre>
                      </details>
                    ))
                  ) : (
                    <p>No content changes yet.</p>
                  )}
                  {(showWorkspace || row.changes.paper) && (
                    <PaperComparison
                      key={`${row.id}:${row.revision}:${row.target_commit}`}
                      paperId={row.paper_id}
                      endpoint={endpoint}
                      revision={row.revision}
                      before={row.before_manuscript?.sha256}
                      changed={row.changes.paper}
                      blocked={!!row.remaining || !!row.historical || row.stale}
                      request={request}
                      renderPdf={renderPdf}
                    />
                  )}
                </section>
                <section className="card">
                  <h3>
                    {showWorkspace ? "Workspace sections" : "Section changes"}
                  </h3>
                  {visibleSections.map((section) => (
                    <div className="staging-item" key={section.id}>
                      <span>
                        {section.title}{" "}
                        {row.changes.tabs[section.id] && (
                          <span className="tag">
                            {row.changes.tabs[section.id].kind}
                          </span>
                        )}{" "}
                        {section.paper_link && (
                          <a
                            href={`/api/papers/${row.paper_id}/artifacts/${section.paper_link.manuscript_sha256}/#page=${section.paper_link.page}`}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Paper page {section.paper_link.page}
                          </a>
                        )}
                      </span>
                      {editable && !row.merge_source_branch && (
                        <button
                          disabled={busy}
                          onClick={() => setForm("section:" + section.id)}
                        >
                          Edit section
                        </button>
                      )}
                    </div>
                  ))}
                  {Object.entries(row.changes.tabs)
                    .filter(([, change]) => change.kind === "removed")
                    .map(([id, change]) => (
                      <p key={id}>
                        {change.title}{" "}
                        <span className="tag">Removed section</span>
                      </p>
                    ))}
                  {!visibleSections.length &&
                    !Object.keys(row.changes.tabs).length && (
                      <p>
                        {showWorkspace
                          ? "No sections. Experiments without a section remain Unassigned after committing."
                          : "No section changes in this draft."}
                      </p>
                    )}
                </section>
                <section>
                  <h3>
                    {showWorkspace
                      ? "Workspace experiments"
                      : "Experiment changes"}
                  </h3>
                  {visibleExperiments.map((experiment) => (
                    <div key={experiment.id}>
                      {row.changes.experiments[experiment.id] && (
                        <p className="staging-change-label">
                          <span className="tag">
                            {row.changes.experiments[experiment.id].kind}
                          </span>
                        </p>
                      )}
                      <ExperimentCard
                        experiment={experiment}
                        tabs={sections}
                        paperId={row.paper_id}
                        editable={editable && !busy && !row.merge_source_branch}
                        edit={() => setForm("experiment:" + experiment.id)}
                        discuss={() => commentBox.current?.focus()}
                      />
                    </div>
                  ))}
                  {Object.entries(row.changes.experiments)
                    .filter(([, change]) => change.kind === "removed")
                    .map(([id, change]) => (
                      <p key={id}>
                        {change.title}{" "}
                        <span className="tag">Removed experiment</span>
                      </p>
                    ))}
                  {!visibleExperiments.length &&
                    !Object.keys(row.changes.experiments).length && (
                      <p>
                        {showWorkspace
                          ? "No experiments yet."
                          : "No experiment changes in this draft."}
                      </p>
                    )}
                </section>
                {!!row.runs.length && (
                  <section className="card">
                    <h3>Experiment runs</h3>
                    {row.runs.map((run) => (
                      <details key={run.id}>
                        <summary>
                          {run.title} · {run.status}
                        </summary>
                        <p>{run.summary}</p>
                        <dl>
                          {[
                            "job_id",
                            "location",
                            "command",
                            "environment",
                            "parameters",
                          ].map((key) => (
                            <div key={key}>
                              <dt>{key.replace("_", " ")}</dt>
                              <dd>
                                <pre>{run[key as keyof typeof run]}</pre>
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </details>
                    ))}
                  </section>
                )}
                <section className="card">
                  <h3>Review discussion</h3>
                  {row.comments.map((c) => (
                    <article key={c.id} className="staging-comment">
                      <strong>{commentAuthor(c.actor)}</strong>
                      <small>
                        {" "}
                        · Revision {c.revision} ·{" "}
                        {new Date(c.created_at).toLocaleString()}
                      </small>
                      <p>{c.body}</p>
                    </article>
                  ))}
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      run(async () => {
                        await request(
                          endpoint + "comments/",
                          "POST",
                          { body: comment, revision: row.revision },
                          crypto.randomUUID(),
                        );
                        setComment("");
                        if (row.historical)
                          setRow(
                            await request(
                              endpoint + `?revision=${row.revision}`,
                            ),
                          );
                        else await refresh();
                      });
                    }}
                  >
                    <label>
                      Comment on revision {row.revision}
                      <textarea
                        ref={commentBox}
                        required
                        maxLength={10000}
                        value={comment}
                        onChange={(e) => setComment(e.target.value)}
                      />
                    </label>
                    <button disabled={busy || loading}>
                      Add review comment
                    </button>
                  </form>
                </section>
                {editable && (
                  <section className="card">
                    <h3>
                      {row.merge_source_branch
                        ? "Review and merge"
                        : "Review and publish"}
                    </h3>
                    <p>
                      Publication creates one commit containing the reviewed
                      paper, experiments and section assignments.
                    </p>
                    {feedbackPanel}
                    <div ref={validationArea}>
                      <div className="inline">
                        {row.merge_source_branch && (
                          <button
                            disabled={busy || row.stale || !!row.remaining}
                            onClick={() => {
                              setError("");
                              setForm("paper");
                            }}
                          >
                            Edit merged paper
                          </button>
                        )}
                        <button
                          disabled={
                            busy ||
                            row.stale ||
                            !!row.remaining ||
                            row.status === "ready"
                          }
                          onClick={() => run(validate, "validation")}
                        >
                          {validating ? "Validating…" : "Validate for review"}
                        </button>
                        {row.can_approve && (
                          <button
                            disabled={busy}
                            onClick={() => run(() => action("request_changes"))}
                          >
                            Request changes
                          </button>
                        )}
                        <button
                          disabled={busy}
                          onClick={() => run(() => action("reject"))}
                        >
                          {row.merge_source_branch
                            ? "Close merge review"
                            : "Close draft"}
                        </button>
                      </div>
                      {error && errorLocation === "validation" && (
                        <div
                          className="banner error staging-validation-error"
                          role="alert"
                          tabIndex={-1}
                          ref={validationErrorBox}
                        >
                          <strong>Validation failed</strong>
                          <pre>{error}</pre>
                          <p>
                            {row.merge_source_branch
                              ? "Use Edit merged paper to correct the source, save it, then try Validate for review again."
                              : "Address the error, then try Validate for review again."}{" "}
                            Your work is still saved.
                          </p>
                        </div>
                      )}
                    </div>
                    {row.can_approve && (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          run(() =>
                            action("publish", {
                              note,
                              expected_head: row.target_commit,
                              ...(row.merge_source_branch
                                ? { expected_source: row.merge_source_commit }
                                : {}),
                              confirmed,
                            }),
                          );
                        }}
                      >
                        <label>
                          Commit message
                          <input
                            required
                            maxLength={1000}
                            value={note}
                            onChange={(e) => setNote(e.target.value)}
                          />
                        </label>
                        <label className="checkbox-label">
                          <input
                            type="checkbox"
                            checked={confirmed}
                            onChange={(e) => setConfirmed(e.target.checked)}
                          />
                          I reviewed revision {row.revision} and its target
                          branch.
                        </label>
                        <button
                          className="primary"
                          disabled={
                            busy ||
                            !confirmed ||
                            row.status !== "ready" ||
                            row.stale ||
                            !!row.remaining
                          }
                        >
                          {row.merge_source_branch
                            ? "Approve and merge"
                            : "Approve and commit"}
                        </button>
                      </form>
                    )}
                  </section>
                )}
              </>
            )}
          </ArtifactContext.Provider>
        )}
        <div className="agent-chat-host" />
      </dialog>
    </>
  );
}

function ProposalSync({
  request,
  paper,
  branch,
}: {
  request: Request;
  paper: string;
  branch: string;
}) {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [unavailable, setUnavailable] = useState(true);
  useEffect(() => {
    let active = true,
      fetching = false;
    async function refresh() {
      if (fetching) return;
      fetching = true;
      try {
        const value = await request<Branch[]>(`papers/${paper}/branches/`);
        if (active) {
          setBranches(value);
          setUnavailable(!value.some((item) => item.name === branch));
        }
      } catch {
        if (active) setUnavailable(true);
      } finally {
        fetching = false;
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [request, paper, branch]);
  return (
    <BranchSync branches={branches} branch={branch} unavailable={unavailable} />
  );
}

function StagedPaper({
  row,
  request,
  renderPdf,
  autoCompile,
  setAutoCompile,
  preferenceSaving,
  close,
  save,
}: {
  row: Proposal;
  request: Request;
  renderPdf: (url: string) => ReactNode;
  autoCompile: boolean;
  setAutoCompile: (v: boolean) => void;
  preferenceSaving: boolean;
  close: () => void;
  save: (source: Source, revision: number) => Promise<void>;
}) {
  const workspace = row.merge_source_branch ? row.state : row.draft_state;
  const sourceInput = useRef<HTMLTextAreaElement>(null);
  const editingRevision = useRef(row.revision);
  const editor = useRef<HTMLFormElement>(null);
  useEffect(() => {
    editor.current?.scrollIntoView({ block: "start" });
    editor.current
      ?.querySelector<HTMLTextAreaElement>("textarea")
      ?.focus({ preventScroll: true });
  }, []);
  const [source, setSource] = useState<Source>(
    () =>
      workspace.manuscript?.source || {
        title: workspace.title,
        body: workspace.manuscript ? "" : toLatex(""),
        format: "latex",
      },
  );
  const [pdf, setPdf] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [compiling, setCompiling] = useState(false);
  const [agentCompile, setAgentCompile] = useState(false);
  const sharedDraft = useEditorDraft({
    paperId: row.paper_id,
    branch: row.branch,
    base: row.base_commit,
    kind: "paper",
    target: row.id,
    proposalId: row.id,
    request,
    payload: {
      document: source,
      description: workspace.description || "",
      compile_error: error,
    },
    apply: (payload) => {
      setSource(payload.document as Source);
      setError("");
      setPdf("");
      setAgentCompile(true);
    },
  });
  const generation = useRef(0),
    pending = useRef(false),
    attempted = useRef(""),
    latest = useRef(source);
  latest.current = source;
  useEffect(
    () => () => {
      if (pdf) URL.revokeObjectURL(pdf);
    },
    [pdf],
  );
  useEffect(() => {
    generation.current++;
    setError("");
    setPdf("");
  }, [source]);
  async function compile() {
    if (pending.current) return;
    pending.current = true;
    attempted.current = JSON.stringify(latest.current);
    setCompiling(true);
    setError("");
    const revision = generation.current;
    try {
      const value = await request<{ pdf_base64: string }>(
        `papers/${row.paper_id}/edit/preview/`,
        "POST",
        {
          branch: row.branch,
          expected_head: row.merge_source_branch
            ? row.target_commit
            : row.base_commit,
          document: latest.current,
          include_source_map: true,
        },
      );
      if (generation.current === revision) setPdf(pdfURL(value.pdf_base64));
    } catch (e) {
      if (generation.current === revision) setError((e as Error).message);
    } finally {
      pending.current = false;
      setCompiling(false);
    }
  }
  useEffect(() => {
    if (
      (!autoCompile && !agentCompile) ||
      compiling ||
      (!agentCompile && attempted.current === JSON.stringify(source))
    )
      return;
    const timer = setTimeout(
      () => {
        setAgentCompile(false);
        void compile();
      },
      agentCompile ? 0 : 3000,
    );
    return () => clearTimeout(timer);
  }, [source, autoCompile, compiling, agentCompile]);
  return (
    <form
      ref={editor}
      className="editor-form staged-paper-editor"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          await sharedDraft.prepareCommit();
          await save(source, editingRevision.current);
          await sharedDraft.finish();
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <h3>
        {row.merge_source_branch ? "Edit merged paper" : "Edit staged paper"}
      </h3>
      <EditorDraftStatus draft={sharedDraft} />
      {workspace.manuscript && !workspace.manuscript.source && (
        <p className="banner">
          This PDF has no saved editable source. Paste its LaTeX source before
          saving a replacement.
        </p>
      )}
      <p>
        {row.merge_source_branch
          ? "Edit the combined manuscript from both branches. Save retains your corrections in this review and requires validation again before merging."
          : "Save retains the draft. Successful compilation is required before it can be published."}
      </p>
      <label>
        Paper title
        <input
          required
          value={source.title}
          onChange={(e) => setSource({ ...source, title: e.target.value })}
        />
      </label>
      <label>
        Source format
        <select
          aria-label="Source format"
          value={source.format}
          onChange={(e) =>
            setSource({ ...source, format: e.target.value as Source["format"] })
          }
        >
          <option value="latex">LaTeX</option>
          <option value="markdown">Markdown</option>
        </select>
      </label>
      <div className="staging-columns">
        <div>
          <span>Paper source</span>
          <SourceEditor
            label="Paper source"
            className="staging-source"
            inputRef={sourceInput}
            value={source.body}
            onChange={(body) => setSource({ ...source, body })}
            latex={source.format === "latex"}
            required
            disabled={busy}
          />
        </div>
        {pdf && <div>{renderPdf(pdf)}</div>}
      </div>
      <label className="checkbox-label">
        <input
          type="checkbox"
          checked={autoCompile}
          disabled={preferenceSaving}
          onChange={(e) => setAutoCompile(e.target.checked)}
        />
        Continuous LaTeX preview (3 seconds idle)
      </label>
      {error && (
        <p className="banner error" role="alert">
          {error}
        </p>
      )}
      <div className="editor-actions">
        <button
          type="button"
          disabled={busy || compiling}
          onClick={() => void compile()}
        >
          {compiling ? "Compiling…" : "Compile preview"}
        </button>
        <button disabled={busy}>
          {busy
            ? "Saving…"
            : row.merge_source_branch
              ? "Save merged paper"
              : "Save staged paper"}
        </button>
        <button type="button" disabled={busy} onClick={close}>
          Cancel edit
        </button>
      </div>
    </form>
  );
}
