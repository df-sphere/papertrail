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
import { stagingRequest } from "./stagingRequests";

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
  resolution: unknown;
};
type Proposal = {
  id: string;
  paper_id: string;
  title: string;
  paper_title?: string;
  branch: string;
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
  historical?: boolean;
  state: Workspace;
  draft_state: Workspace;
  before_manuscript: Manuscript;
  base_manuscript: Manuscript;
  remaining: number;
  conflicts: Conflict[];
  diff: { path: string; patch: string; truncated: boolean }[];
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
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [form, setForm] = useState("");
  const [pdf, setPdf] = useState(""),
    [note, setNote] = useState(""),
    [confirmed, setConfirmed] = useState(false);
  const [comment, setComment] = useState(""),
    [newTitle, setNewTitle] = useState(""),
    [newBranch, setNewBranch] = useState(branch);
  const dialog = useRef<HTMLDialogElement>(null),
    acting = useRef(false),
    retry = useRef<{ body: string; key: string } | null>(null);
  const commentBox = useRef<HTMLTextAreaElement>(null);
  const creationRetry = useRef<{
    signature: string; key: string;
    body: { title: string; branch: string; expected_head: string; review_first: boolean };
  } | null>(null);
  const endpoint = row ? `papers/${row.paper_id}/staging/${row.id}/` : "";
  function timedRequest<T>(path: string, method = "GET", body?: unknown, key?: string) {
    return stagingRequest(signal => request<T>(path, method, body, key, {signal}));
  }
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  useEffect(() => {
    const owned = branches.filter(item => !item.review && item.can_edit);
    setNewBranch(current => owned.some(item => item.name === current)
      ? current : owned.find(item => item.name === branch)?.name || owned[0]?.name || "");
  }, [branch, branches]);
  useEffect(() => {
    setConfirmed(false);
    setPdf("");
  }, [row?.id, row?.revision]);
  useEffect(
    () => () => {
      if (pdf) URL.revokeObjectURL(pdf);
    },
    [pdf],
  );
  function choose(value: { paper: string; id: string } | null, created?: Proposal) {
    setRow(created || null);
    setLink(value);
    setForm("");
    setError("");
    setPdf("");
    setNote("");
    setComment("");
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
    if (link)
      setRow(
        await timedRequest<Proposal>(`papers/${link.paper}/staging/${link.id}/`),
      );
    else
      setItems(
        (
          await timedRequest<{ items: Proposal[] }>(
            `staging/?mine=${mine ? 1 : 0}&closed=${closed ? 1 : 0}`,
          )
        ).items,
      );
  }
  useEffect(() => {
    if (!open) return;
    // Creation already returned the complete draft. Show it immediately rather
    // than discarding it and waiting for an unnecessary second request.
    if (link && row?.id === link.id && row.paper_id === link.paper) return;
    let active = true;
    setError("");
    setBusy(true);
    const fetch = link
      ? timedRequest<Proposal>(`papers/${link.paper}/staging/${link.id}/`).then(
          (value) => {
            if (active) setRow(value);
          },
        )
      : timedRequest<{ items: Proposal[] }>(
          `staging/?mine=${mine ? 1 : 0}&closed=${closed ? 1 : 0}`,
        ).then((value) => {
          if (active) setItems(value.items);
        });
    void fetch
      .catch((e) => {
        if (active) setError(e.message);
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [open, link, mine, closed]);
  async function act(fn: () => Promise<void>) {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    setError("");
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
  function run(fn: () => Promise<void>) {
    void act(fn).catch(() => {});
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
    setForm("");
    if (value.status === "published")
      await props.published(value.paper_id, value.branch);
  }
  const editable =
    !!row?.can_edit && !row.historical && openStates.has(row.status);
  const sections = row ? orderedTabs(row.state.tabs) : [];
  const conflict = row?.conflicts.find((c) => c.resolution === null);
  return (
    <>
      <button
        aria-label="Tools · Agent staging"
        disabled={blocked}
        onClick={() => setOpen(true)}
      >
        <Layers size={16} /> Staging
      </button>
      <dialog
        ref={dialog}
        className="staging-dialog"
        aria-label="Staging workspace"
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
            <p className="eyebrow">TOOLS · HUMAN & AGENT WORK</p>
            <h2>{row?.title || "Staging"}</h2>
          </div>
          <button
            aria-label="Close staging"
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
          <div className="banner error" role="alert">
            {error}{" "}
            {!form && (
              <button disabled={busy} onClick={() => run(refresh)}>
                Reload
              </button>
            )}
          </div>
        )}
        {busy && <p role="status">Working…</p>}
        {link && !row && !busy && !error && <p>Loading proposal…</p>}
        {!link && (
          <>
            <p>
              Unpublished experiments, sections and paper edits, reviewed and
              committed together. All paper participants can view and comment.
            </p>
            <div className="inline">
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={mine}
                  onChange={(e) => setMine(e.target.checked)}
                />
                My staging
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
                    const signature = JSON.stringify({ paperId, branch: newBranch, title: newTitle });
                    if (creationRetry.current?.signature !== signature) {
                      const current = await timedRequest<{ id: string }>(
                        `papers/${paperId}/?branch=${encodeURIComponent(newBranch)}`,
                      );
                      creationRetry.current = {
                        signature, key: crypto.randomUUID(),
                        body: { title: newTitle, branch: newBranch, expected_head: current.id, review_first: true },
                      };
                    }
                    let value: Proposal;
                    try {
                      value = await timedRequest<Proposal>(
                        `papers/${paperId}/staging/`, "POST",
                        creationRetry.current.body, creationRetry.current.key,
                      );
                    } catch (error) {
                      const status = (error as { status?: number }).status;
                      // An explicit rejection (e.g. a changed branch head) did
                      // not create a draft; allow the next attempt to refresh.
                      if (status && status >= 400 && status < 500) creationRetry.current = null;
                      throw error;
                    }
                    creationRetry.current = null;
                    choose({ paper: value.paper_id, id: value.id }, value);
                    setNewTitle("");
                  });
                }}
              >
                <label>
                  Proposal title
                  <input
                    required
                    maxLength={240}
                    value={newTitle}
                    onChange={(e) => setNewTitle(e.target.value)}
                  />
                </label>
                <label>
                  Branch
                  <select
                    aria-label="Branch"
                    value={newBranch}
                    onChange={(e) => setNewBranch(e.target.value)}
                  >
                    {branches
                      .filter((b) => !b.review && b.can_edit)
                      .map((b) => (
                        <option key={b.name}>{b.name}</option>
                      ))}
                  </select>
                </label>
                <button
                  disabled={
                    busy ||
                    !branches.some((b) => b.name === newBranch && b.can_edit)
                  }
                >
                  <Plus size={15} />
                  New proposal
                </button>
              </form>
            )}
            {!items.length && !busy && (
              <p className="empty">No proposals in this view.</p>
            )}
            {items.map((item) => (
              <article className="card staging-item" key={item.id}>
                <div>
                  <h3>{item.title}</h3>
                  <p>
                    {item.paper_title} · <code>{item.branch}</code>
                  </p>
                  <small>
                    {commentAuthor(item.actor)} ·{" "}
                    {item.stale ? "Needs update" : labels[item.status]} ·
                    Revision {item.revision}
                  </small>
                </div>
                <button
                  onClick={() => choose({ paper: item.paper_id, id: item.id })}
                >
                  Open proposal
                </button>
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
                All proposals
              </button>
              <a href={row.review_url}>Review link</a>
              <code>{row.branch}</code>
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
            {row.result_commit && <ProposalSync request={request} paper={row.paper_id} branch={row.branch} />}
            {row.result_commit && (
              <p role="status">
                Published in commit <code>{row.result_commit}</code>.
              </p>
            )}
            {!form && (
              <div className="inline">
                <label>
                  Proposal revision
                  <select
                    disabled={busy}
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
                The branch has advanced. Refresh the comparison and review the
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
                <p>{conflict.path.join(" / ")}</p>
                <div className="staging-columns">
                  <div>
                    <h4>Current branch</h4>
                    <pre>
                      {typeof conflict.current === "string"
                        ? conflict.current
                        : JSON.stringify(conflict.current, null, 2)}
                    </pre>
                    <button
                      disabled={!editable || busy || row.stale}
                      onClick={() =>
                        run(() =>
                          action("resolve", {
                            conflict_id: conflict.id,
                            choice: "current",
                          }),
                        )
                      }
                    >
                      Keep current
                    </button>
                  </div>
                  <div>
                    <h4>Proposed changes</h4>
                    <pre>
                      {typeof conflict.incoming === "string"
                        ? conflict.incoming
                        : JSON.stringify(conflict.incoming, null, 2)}
                    </pre>
                    <button
                      disabled={!editable || busy || row.stale}
                      onClick={() =>
                        run(() =>
                          action("resolve", {
                            conflict_id: conflict.id,
                            choice: "incoming",
                          }),
                        )
                      }
                    >
                      Keep proposed
                    </button>
                  </div>
                </div>
                {conflict.allow_custom && (
                  <form
                    key={conflict.id}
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
                        defaultValue={String(conflict.incoming || "")}
                      />
                    </label>
                    <button disabled={!editable || busy || row.stale}>
                      Use combined text
                    </button>
                  </form>
                )}
              </section>
            )}
            {editable && !form && (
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
                <button disabled={busy} onClick={() => setForm("section:new")}>
                  Add section
                </button>
              </div>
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
                save={(source) =>
                  act(() =>
                    action("save", {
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
                <section className="card">
                  <h3>Paper and workspace diff</h3>
                  {row.diff.length ? (
                    row.diff.map((d) => (
                      <details key={d.path} open={d.path !== "workspace.json"}>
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
                  <button
                    disabled={busy || !!row.remaining || !!row.historical}
                    onClick={() =>
                      run(async () => {
                        const result = await request<{
                          pdf_base64: string;
                          revision: number;
                        }>(endpoint + "preview/", "POST", {
                          expected_revision: row.revision,
                        });
                        setPdf(pdfURL(result.pdf_base64));
                      })
                    }
                  >
                    Compile proposed paper
                  </button>
                  {(pdf || row.before_manuscript?.sha256) && (
                    <div className="staging-columns">
                      {row.before_manuscript?.sha256 && (
                        <div>
                          <h4>Current paper</h4>
                          {renderPdf(
                            `/api/papers/${row.paper_id}/artifacts/${row.before_manuscript.sha256}/`,
                          )}
                        </div>
                      )}
                      {pdf && (
                        <div>
                          <h4>Proposed paper · revision {row.revision}</h4>
                          {renderPdf(pdf)}
                        </div>
                      )}
                    </div>
                  )}
                </section>
                <section className="card">
                  <h3>Proposed sections</h3>
                  {sections.map((section) => (
                    <div className="staging-item" key={section.id}>
                      <span>
                        {section.title}{" "}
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
                      {editable && (
                        <button
                          disabled={busy}
                          onClick={() => setForm("section:" + section.id)}
                        >
                          Edit section
                        </button>
                      )}
                    </div>
                  ))}
                  {!sections.length && (
                    <p>
                      No sections. Unlinked experiments remain unassigned after
                      publication.
                    </p>
                  )}
                </section>
                <section>
                  <h3>Proposed experiment results</h3>
                  {Object.values(row.state.experiments)
                    .filter((e) => !e.deleted)
                    .map((experiment) => (
                      <ExperimentCard
                        key={experiment.id}
                        experiment={experiment}
                        tabs={sections}
                        paperId={row.paper_id}
                        editable={editable && !busy}
                        edit={() => setForm("experiment:" + experiment.id)}
                        discuss={() => commentBox.current?.focus()}
                      />
                    ))}
                  {!Object.keys(row.state.experiments).length && (
                    <p>No experiments yet.</p>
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
                    <button disabled={busy}>Add review comment</button>
                  </form>
                </section>
                {editable && (
                  <section className="card">
                    <h3>Review and publish</h3>
                    <p>
                      Publication creates one commit containing the reviewed
                      paper, experiments and section assignments.
                    </p>
                    <div className="inline">
                      <button
                        disabled={busy || row.stale || !!row.remaining}
                        onClick={() => run(() => action("submit"))}
                      >
                        Validate for review
                      </button>
                      {row.can_approve && (
                        <>
                          <button
                            disabled={busy}
                            onClick={() => run(() => action("request_changes"))}
                          >
                            Request changes
                          </button>
                          <button
                            disabled={busy}
                            onClick={() => run(() => action("reject"))}
                          >
                            Close proposal
                          </button>
                        </>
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
                          Approve and commit
                        </button>
                      </form>
                    )}
                  </section>
                )}
              </>
            )}
          </ArtifactContext.Provider>
        )}
      </dialog>
    </>
  );
}

function ProposalSync({ request, paper, branch }: { request: Request; paper: string; branch: string }) {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [unavailable, setUnavailable] = useState(true);
  useEffect(() => {
    let active = true, fetching = false;
    async function refresh() {
      if (fetching) return;
      fetching = true;
      try {
        const value = await request<Branch[]>(`papers/${paper}/branches/`);
        if (active) { setBranches(value); setUnavailable(!value.some(item => item.name === branch)); }
      } catch { if (active) setUnavailable(true); }
      finally { fetching = false; }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [request, paper, branch]);
  return <BranchSync branches={branches} branch={branch} unavailable={unavailable} />;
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
  save: (source: Source) => Promise<void>;
}) {
  const [source, setSource] = useState<Source>(
    () =>
      row.draft_state.manuscript?.source || {
        title: row.draft_state.title,
        body: row.draft_state.manuscript ? "" : toLatex(""),
        format: "latex",
      },
  );
  const [pdf, setPdf] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [compiling, setCompiling] = useState(false);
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
          expected_head: row.base_commit,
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
      !autoCompile ||
      compiling ||
      attempted.current === JSON.stringify(source)
    )
      return;
    const timer = setTimeout(() => void compile(), 3000);
    return () => clearTimeout(timer);
  }, [source, autoCompile, compiling]);
  return (
    <form
      className="editor-form staged-paper-editor"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          await save(source);
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <h3>Edit staged paper</h3>
      {row.draft_state.manuscript && !row.draft_state.manuscript.source && <p className="banner">This PDF has no saved editable source. Paste its LaTeX source before saving a replacement.</p>}
      <p>
        Save retains the draft. Successful compilation is required before it can
        be published.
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
        <label>
          Paper source
          <textarea
            aria-label="Paper source"
            className="staging-source"
            spellCheck={false}
            required
            value={source.body}
            onChange={(e) => setSource({ ...source, body: e.target.value })}
          />
        </label>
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
          {busy ? "Saving…" : "Save staged paper"}
        </button>
        <button type="button" disabled={busy} onClick={close}>
          Cancel edit
        </button>
      </div>
    </form>
  );
}
