import React, {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createRoot } from "react-dom/client";
import {
  BookOpen,
  FlaskConical,
  ListTodo,
  History,
  Plus,
  ArrowUpRight,
  GitBranch,
  GitMerge,
  MessageSquare,
  Check,
  Download,
  Upload,
  X,
  Settings,
  LogOut,
  Bot,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Search,
  Pencil,
  FileDiff,
  ArrowUp,
  ArrowDown,
} from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import "./style.css";
import "./theme.css";
import { AnchorComment, AnchorNote } from "./AnchorComment";
import { Pdf } from "./PdfViewer";
import { ZoomControl } from "./ZoomControl";
import { paperPdfName } from "./paperFile";
import type { Anchor, AnchorInput, Placement } from "./anchors";
import { commentPageGroup } from "./paperReading";
import { Pending, type PendingItem } from "./Pending";
import { SettingsTabs } from "./SettingsTabs";
import { EmailSettings } from "./EmailSettings";
import { readPendingLink, clearPendingLocation } from "./pendingLinks";
import { General, type RoomDestination } from "./General";
import { Chat } from "./Chat";
import {
  PresencePulse,
  AgentRequests,
  AgentReplyPreferences,
  type AgentRequest,
} from "./AgentActivity";
import { getChatDraft } from "./chatState";
import { MergePanel, HistoryGraph, type Branch, type Proposal } from "./Review";
import { PaperEditor, type Source } from "./Editor";
import { CompareCommits } from "./Compare";
import { ConflictReviews } from "./Conflicts";
import { ConflictInbox } from "./ConflictInbox";
import { StagingTools } from "./Staging";
import { AgentPermissions } from "./AgentPermissions";
import { AgentApprovals } from "./AgentApprovals";
import { CreateUserForm, UserAccounts } from "./Users";
import { Collaborators } from "./Collaborators";
import {
  conflictLocation,
  readConflictLink,
  type ConflictLink,
} from "./conflictLinks";
import type { PdfNavigation, SourcePage } from "./previewNavigation";
import { ExperimentCard, ExperimentForm } from "./Research";
import { ExperimentTree, SectionForm, SectionMembershipForm } from "./Sections";
import type { EvidenceUpload } from "./evidence";
import { useAccountPreferences } from "./useAccountPreferences";
import { AddPaperForm, BranchSync, PaperManagement } from "./Repositories";
import {
  commentAuthor,
  recipientLabel,
  recipientCommand,
  type CommentActor,
  type Recipient,
} from "./comments";
import {
  orderedTabs,
  paperDestination,
  visibleTab,
  tabTarget,
  discussionTab,
  moveTab,
  type Experiment,
  type SectionTab,
  type Target,
} from "./sections";
pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

type Actor = CommentActor;
type Task = { id: string; title: string; owner: string; status: string };
type Thread = {
  anchor?: Anchor;
  display_anchor?: Anchor;
  id: string;
  commit_id: string;
  branch: string;
  version: string;
  target: { kind: string; id: string; paper_version?: string | null };
  resolved: boolean;
  deleted?: unknown;
  comments: {
    id: string;
    body: string;
    actor: Actor;
    recipient?: Recipient;
    created_at: string;
    commit_id?: string;
    agent_requests?: AgentRequest[];
  }[];
};
type DiscussionData = {
  paper_id: string;
  branch: string;
  commit_id: string;
  revision: number;
  threads: Record<string, Thread>;
  backup: { state: string; message: string; checked_at: string | null };
};
type Snapshot = {
  title: string;
  description: string;
  synthetic: boolean;
  manuscript: null | { sha256: string; name: string; source?: Source };
  experiments: Record<string, Experiment>;
  tasks: Record<string, Task>;
  threads: Record<string, Thread>;
  tabs?: Record<string, SectionTab>;
};
type Commit = {
  id: string;
  paper_id: string;
  current_head: string;
  git_commit: string;
  sequence: number;
  parent: string | null;
  parents?: string[];
  branch: string;
  current_branch: string;
  branch_history: string[];
  note: string;
  created_at: string;
  actor: Actor;
  state: Snapshot;
};
type Paper = {
  id: string;
  number: number;
  download_name: string;
  title: string;
  role: string;
  synthetic: boolean;
  head: string;
  git_url?: string;
  ssh_key_id?: string | null;
};
type Session = {
  user: null | { username: string; name: string; label: string; root: boolean };
  csrf: string;
  local_preview: boolean;
  demo_login?: { username: string; password: string } | null;
};
type Command = Record<string, unknown>;
let csrf = "";
async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
  options?: { signal?: AbortSignal },
): Promise<T> {
  const headers: Record<string, string> = { "X-CSRFToken": csrf };
  if (key) headers["Idempotency-Key"] = key;
  const form = body instanceof FormData;
  if (body && !form) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/" + path, {
    method,
    credentials: "same-origin",
    headers,
    body: body ? (form ? body : JSON.stringify(body)) : undefined,
    signal: options?.signal,
  });
  const result = await response.json().catch(() => ({
    detail: `Request failed (${response.status}). Refresh your session and retry.`,
  }));
  if (!response.ok)
    throw Object.assign(new Error(result.detail || JSON.stringify(result)), {
      status: response.status,
      conflict_review: result.conflict_review,
    });
  return result;
}
const when = (date: string) =>
  new Date(date).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
function Empty({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="empty">
      <BookOpen size={30} />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  return (
    <div className="overlay">
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="modal"
      >
        <header>
          <h2>{title}</h2>
          <button className="icon" aria-label="Close" onClick={close}>
            <X size={20} />
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}

function DiscussionGroup({
  title,
  collapsed,
  focused,
  children,
}: {
  title: string;
  collapsed: boolean;
  focused: boolean;
  children: React.ReactNode;
}) {
  const details = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (focused && details.current) details.current.open = true;
  }, [focused]);
  return collapsed ? (
    <details className="paper-discussion-group" ref={details}>
      <summary>{title}</summary>
      {children}
    </details>
  ) : (
    <section className="paper-page-discussion" aria-label={title}>
      {children}
    </section>
  );
}

function Discussion({
  threads,
  readonly,
  save,
  root,
  version,
  target,
  participants,
  commitId,
  showResolved,
  inspectCommit,
  focusedThread,
  focusRequest,
  scrollToThread = true,
  anchorNote,
  hideComposer,
  pageScope,
}: {
  pageScope?: { page: number; placements: Record<string, Placement> };
  focusRequest?: number;
  scrollToThread?: boolean;
  anchorNote?: (thread: Thread) => React.ReactNode;
  hideComposer?: boolean;
  focusedThread?: string;
  threads: Thread[];
  readonly: boolean;
  save: (c: Command, n: string) => Promise<void>;
  root: boolean;
  version: string | null;
  target: Target;
  participants: Recipient[];
  commitId: string;
  showResolved: boolean;
  inspectCommit: (id: string) => void;
}) {
  useEffect(() => {
    if (focusedThread && scrollToThread)
      requestAnimationFrame(() => {
        const card = document.getElementById("discussion-" + focusedThread);
        card?.scrollIntoView({ block: "center" });
        card?.focus({ preventScroll: true });
      });
  }, [
    focusedThread,
    focusRequest,
    scrollToThread,
    threads.map((t) => t.id).join("|"),
  ]);
  const draftId = useId();
  const [draft, setDraft] = useState(""),
    [reply, setReply] = useState(""),
    [recipient, setRecipient] = useState("general");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [thisCommitOnly, setThisCommitOnly] = useState(false);
  useEffect(() => {
    if (focusedThread) {
      setThisCommitOnly(false);
      setExpanded((v) => ({ ...v, [focusedThread]: true }));
    }
  }, [focusedThread, focusRequest]);
  useEffect(() => {
    setExpanded((current) =>
      Object.fromEntries(
        Object.entries(current).filter(
          ([id]) => threads.find((t) => t.id === id)?.resolved,
        ),
      ),
    );
  }, [
    threads
      .filter((t) => t.resolved)
      .map((t) => t.id)
      .join("|"),
  ]);
  const visibleThreads = threads.filter(
    (t) =>
      (showResolved || !t.resolved) &&
      (!thisCommitOnly || t.commit_id === commitId),
  );
  const groups = pageScope
    ? [
        {
          id: "page",
          title: `Page ${pageScope.page} comments`,
          rows: visibleThreads.filter(
            (t) =>
              commentPageGroup(t, pageScope.placements, pageScope.page) ===
              "page",
          ),
          collapsed: false,
        },
        {
          id: "general",
          title: "General comments",
          rows: visibleThreads.filter(
            (t) =>
              commentPageGroup(t, pageScope.placements, pageScope.page) ===
              "general",
          ),
          collapsed: true,
        },
        {
          id: "unlocated",
          title: "Location needs review",
          rows: visibleThreads.filter(
            (t) =>
              commentPageGroup(t, pageScope.placements, pageScope.page) ===
              "unlocated",
          ),
          collapsed: true,
        },
      ]
    : [
        {
          id: "all",
          title: "Discussion",
          rows: visibleThreads,
          collapsed: false,
        },
      ];
  return (
    <>
      <div className="discussion-heading">
        <h3>
          {pageScope ? `Page ${pageScope.page} comments` : "Discussion"}{" "}
          <span className="count">{groups[0].rows.length}</span>
        </h3>
        <span className="live-dot">Visible to all paper participants</span>
      </div>
      <label className="checkbox-label discussion-filter">
        <input
          type="checkbox"
          checked={thisCommitOnly}
          onChange={(e) => setThisCommitOnly(e.target.checked)}
        />
        This commit only
      </label>
      {groups
        .filter((group) => !group.collapsed || group.rows.length > 0)
        .map((group) => (
          <DiscussionGroup
            key={group.id}
            title={
              group.title + (group.collapsed ? ` (${group.rows.length})` : "")
            }
            collapsed={group.collapsed}
            focused={group.rows.some((t) => t.id === focusedThread)}
          >
            <div className="threads">
              {!group.rows.length && (
                <p className="muted">
                  {pageScope
                    ? "No comments on this page. Select text or an area to add one."
                    : "Start the conversation. Humans and agents see the same thread."}
                </p>
              )}
              {group.rows.map((t) => (
                <article
                  className={
                    "thread " +
                    (t.resolved ? "resolved " : "") +
                    (focusedThread === t.id ? "selected-thread" : "")
                  }
                  key={t.id}
                  id={"discussion-" + t.id}
                  data-thread-id={t.id}
                  tabIndex={-1}
                  aria-current={focusedThread === t.id ? "true" : undefined}
                >
                  <div className="thread-status">
                    <span>{t.resolved ? "Resolved" : "Open discussion"}</span>
                    {focusedThread === t.id && (
                      <strong className="selected-comment-label">
                        Selected comment
                      </strong>
                    )}
                    {t.resolved && (
                      <button
                        className="subtle"
                        aria-expanded={!!expanded[t.id]}
                        onClick={() =>
                          setExpanded((current) => ({
                            ...current,
                            [t.id]: !current[t.id],
                          }))
                        }
                      >
                        {expanded[t.id]
                          ? "Collapse resolved discussion"
                          : "Expand resolved discussion"}
                      </button>
                    )}
                    {t.target.kind === "paper" &&
                      t.target.paper_version !== version && (
                        <span>Earlier manuscript</span>
                      )}
                  </div>
                  <button
                    className="comment-origin subtle"
                    onClick={() => inspectCommit(t.commit_id)}
                  >
                    Originally posted on commit {t.commit_id.slice(0, 8)}
                  </button>
                  {(!t.resolved || expanded[t.id]) && anchorNote?.(t)}
                  {t.resolved && !expanded[t.id] ? (
                    <>
                      {t.comments[0] && (
                        <div className="author">
                          <strong>{commentAuthor(t.comments[0].actor)}</strong>
                          <span className="comment-recipient">
                            → {recipientLabel(t.comments[0].recipient)}
                          </span>
                          <span>
                            {t.comments.length}{" "}
                            {t.comments.length === 1 ? "comment" : "comments"}
                          </span>
                        </div>
                      )}
                      <p className="resolved-summary">{t.comments[0]?.body}</p>
                    </>
                  ) : (
                    <>
                      {t.comments.map((c) => (
                        <div className="comment" key={c.id}>
                          <div className="author">
                            <span
                              className={
                                "avatar " +
                                (c.actor.kind === "agent" ? "agent" : "")
                              }
                            >
                              {c.actor.kind === "agent" ? (
                                <Bot size={14} />
                              ) : (
                                commentAuthor(c.actor)[0]
                              )}
                            </span>
                            <strong>{commentAuthor(c.actor)}</strong>
                            <span className="comment-recipient">
                              → {recipientLabel(c.recipient)}
                            </span>
                            <time>{when(c.created_at)}</time>
                          </div>
                          <p>{c.body}</p>
                          <AgentRequests
                            items={c.agent_requests}
                            request={api}
                          />
                        </div>
                      ))}
                      {!readonly && (
                        <div className="thread-actions">
                          <button
                            onClick={() => {
                              setReply(t.id);
                              setDraft("");
                              setRecipient("general");
                            }}
                          >
                            Reply
                          </button>
                          <button
                            onClick={() =>
                              void save(
                                {
                                  type: "resolve",
                                  id: t.id,
                                  resolved: !t.resolved,
                                  expected_version: t.version,
                                },
                                t.resolved
                                  ? "Reopened discussion"
                                  : "Resolved discussion",
                              ).catch(() => {})
                            }
                          >
                            {t.resolved ? "Reopen" : "Resolve"}
                          </button>
                          {root && (
                            <button
                              onClick={() => {
                                const reason = window.prompt(
                                  "Reason for deleting this discussion (retained in history):",
                                );
                                if (reason)
                                  void save(
                                    {
                                      type: "delete",
                                      kind: "comment",
                                      id: t.id,
                                      reason,
                                      expected_version: t.version,
                                    },
                                    reason,
                                  ).catch(() => {});
                              }}
                            >
                              Delete
                            </button>
                          )}
                        </div>
                      )}
                    </>
                  )}
                </article>
              ))}
            </div>
          </DiscussionGroup>
        ))}
      {!readonly && !hideComposer && (
        <form
          className="composer"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!draft.trim()) return;
            try {
              await save(
                {
                  type: "comment",
                  body: draft,
                  target,
                  recipient: recipientCommand(recipient, participants),
                  ...(reply ? { thread_id: reply } : {}),
                },
                reply ? "Replied to discussion" : "Opened a discussion",
              );
              setDraft("");
              setReply("");
              setRecipient("general");
            } catch {
              /* preserve draft */
            }
          }}
        >
          {reply && (
            <div className="inline">
              Replying to thread{" "}
              <button type="button" onClick={() => setReply("")}>
                Cancel reply
              </button>
            </div>
          )}
          <label htmlFor={draftId}>
            {reply
              ? "Your reply"
              : pageScope
                ? "Add a general paper comment"
                : "Add a review note"}
          </label>
          <textarea
            id={draftId}
            placeholder="Share a question, finding, or decision…"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            required
          />
          <label htmlFor={`${draftId}-recipient`}>To</label>
          <select
            id={`${draftId}-recipient`}
            value={recipient}
            onChange={(e) => setRecipient(e.target.value)}
          >
            <option value="general">General</option>
            <optgroup label="Users">
              {participants
                .filter((item) => item.kind === "user")
                .map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
            </optgroup>
            <optgroup label="Agents">
              {participants
                .filter((item) => item.kind === "agent")
                .map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
            </optgroup>
          </select>
          <small>
            The recipient indicates who should respond. Everyone with access to
            this paper can read the comment.
          </small>
          <button className="primary" type="submit">
            Post comment <ArrowUpRight size={15} />
          </button>
          <small>
            Saved to the database against commit {commitId.slice(0, 8)}.
            Comments stay open across later revisions until resolved.
          </small>
        </form>
      )}
    </>
  );
}

function App() {
  const [session, setSession] = useState<Session | null>(null),
    [papers, setPapers] = useState<Paper[]>([]),
    [paperId, setPaperId] = useState(""),
    [loadedRecord, setRecord] = useState<Commit | null>(null),
    [history, setHistory] = useState<Commit[]>([]),
    [selected, setSelected] = useState(""),
    [branch, setBranch] = useState("master"),
    [branches, setBranches] = useState<Branch[]>([]),
    [syncUnavailable, setSyncUnavailable] = useState(false),
    [discussionData, setDiscussionData] = useState<DiscussionData | null>(null),
    [discussionError, setDiscussionError] = useState(""),
    [discussionBusy, setDiscussionBusy] = useState(false),
    [proposals, setProposals] = useState<Proposal[]>([]),
    [participants, setParticipants] = useState<Recipient[]>([]),
    [tab, setTab] = useState("Paper"),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [modal, setModal] = useState(""),
    [experimentId, setExperimentId] = useState(""),
    [editing, setEditing] = useState(false),
    [comparing, setComparing] = useState(false),
    [activeConflict, setActiveConflict] = useState(""),
    [reviewDestination, setReviewDestination] = useState<
      (ConflictLink & { branch: string; account: string }) | null
    >(null),
    [conflictLinkError, setConflictLinkError] = useState(""),
    [papersAccount, setPapersAccount] = useState(""),
    [target, setTarget] = useState<{ kind: string; id: string }>({
      kind: "paper",
      id: "paper",
    }),
    [newer, setNewer] = useState(false);
  const [mergeRequested, setMergeRequested] = useState(0);
  const [anchorDraft, setAnchorDraft] = useState<{
    view: string;
    anchor: AnchorInput;
    thread?: { id: string; version: string };
  }>();
  const [reattach, setReattach] = useState<{
    view: string;
    id: string;
    version: string;
  }>();
  const [anchorPlacements, setAnchorPlacements] = useState<{
    view: string;
    values: Record<string, Placement>;
  }>();

  const [pendingCount, setPendingCount] = useState(0),
    [pendingRefresh, setPendingRefresh] = useState(0);
  const [legacyDestination, setLegacyDestination] = useState<{
    paper: string;
    id: string;
    request: number;
  }>();
  const [roomDestination, setRoomDestination] = useState<RoomDestination>();
  const [focusedDiscussion, setFocusedDiscussion] = useState<{
    paper: string;
    branch: string;
    id: string;
    target: Target;
    request?: number;
    destination?: "paper" | "discussion";
  }>();
  useEffect(() => {
    setPendingCount(0);
  }, [paperId, session?.user?.username]);
  useEffect(() => {
    if (!paperId || !session?.user) return;
    const controller = new AbortController();
    let active = true,
      running = false;
    const refresh = async () => {
      if (running) return;
      running = true;
      try {
        const result = await api<{ pending_count: number }>(
          `papers/${paperId}/pending/`,
          "GET",
          undefined,
          undefined,
          { signal: controller.signal },
        );
        if (active) setPendingCount(result.pending_count);
      } catch {
        /* Pending itself provides a retry with its error. */
      } finally {
        running = false;
      }
    };
    void refresh();
    const timer = setInterval(refresh, 30000);
    return () => {
      active = false;
      controller.abort();
      clearInterval(timer);
    };
  }, [
    paperId,
    session?.user?.username,
    pendingRefresh,
    discussionData,
    proposals,
  ]);
  const preferences = useAccountPreferences(session?.user?.username || "", api);
  const {
    darkMode,
    originalPaperColors,
    showPaperComments,
    showExperimentComments,
  } = preferences.values;
  const setOriginalPaperColors = (value: boolean) => {
    void preferences.update("originalPaperColors", value);
  };
  useEffect(() => {
    if (!showExperimentComments) setTarget(tabTarget(tab));
  }, [showExperimentComments]);
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = darkMode ? "dark" : "light";
  }, [darkMode]);
  // Never render an old branch/revision while the next snapshot is loading.
  const record =
    loadedRecord?.paper_id === paperId &&
    loadedRecord.current_branch === branch &&
    (selected
      ? loadedRecord.id === selected
      : loadedRecord.id === loadedRecord.current_head)
      ? loadedRecord
      : null;
  const currentPaper = papers.find((paper) => paper.id === paperId);
  const pdfDownloadName = paperPdfName(
    currentPaper?.number,
    record?.state.title || currentPaper?.title || "",
  );
  const [paperNavigation, setPaperNavigation] = useState<
    | (PdfNavigation & { paperId: string; branch: string; commit: string })
    | undefined
  >();
  const [focusedExperiment, setFocusedExperiment] = useState<{
    id: string;
    view: string;
    request: number;
  } | null>(null);
  const navigationSequence = useRef(0);
  const generation = useRef(0),
    saving = useRef(false),
    retry = useRef<{ signature: string; key: string } | null>(null),
    paperRef = useRef(paperId + "|" + branch + "|" + selected);
  const commenting = useRef(false),
    commentRetry = useRef<{ signature: string; key: string } | null>(null);
  const accountRef = useRef(session?.user?.username);
  accountRef.current = session?.user?.username;
  paperRef.current = paperId + "|" + branch + "|" + selected;
  const refreshState = useRef({
    editing,
    modal,
    busy,
    selected,
    branch,
    paperId,
    record,
  });
  refreshState.current = {
    editing,
    modal,
    busy,
    selected,
    branch,
    paperId,
    record,
  };
  const initialConflictLink = useRef(window.location.search);
  const initialPendingLink = useRef(window.location.search);
  const [pendingDestination, setPendingDestination] = useState<{
    paper: string;
    focus: string;
  }>();
  useEffect(() => {
    if (
      !session?.user ||
      papersAccount !== session.user.username ||
      !initialPendingLink.current
    )
      return;
    const link = readPendingLink(initialPendingLink.current);
    initialPendingLink.current = "";
    if (!link) return;
    if (!papers.some((paper) => paper.id === link.paper)) {
      setError(
        "This notification's paper is no longer available to your account.",
      );
      return;
    }
    setPaperId(link.paper);
    setBranch("master");
    setSelected("");
    navigateTab("Pending");
    setPendingDestination(link);
  }, [papersAccount, session?.user?.username]);
  function selectConflict(id: string) {
    setActiveConflict(id);
    window.history.replaceState(
      null,
      "",
      conflictLocation(
        window.location.href,
        id ? { paper_id: paperId, id } : null,
      ),
    );
  }
  useEffect(() => {
    if (initialConflictLink.current) setActiveConflict("");
    else selectConflict("");
  }, [paperId, branch, session?.user?.username]);
  async function openConflict(link: ConflictLink) {
    if (editing || modal || comparing || activeConflict)
      throw new Error(
        "Close the open form or review before opening another conflict.",
      );
    const account = accountRef.current,
      view = paperRef.current;
    const detail = await api<ConflictLink & { branch: string }>(
      `papers/${link.paper_id}/conflicts/${link.id}/`,
    );
    if (!account || account !== accountRef.current || view !== paperRef.current)
      throw new Error(
        "The workspace changed. Open the review again from Conflicts.",
      );
    setConflictLinkError("");
    setSelected("");
    setPaperId(link.paper_id);
    setBranch(detail.branch);
    setTab("Paper");
    if (paperId === link.paper_id && branch === detail.branch && !selected) {
      setRecord(null);
      void load(link.paper_id, "", detail.branch);
    }
    setReviewDestination({ ...link, branch: detail.branch, account });
  }
  useEffect(() => {
    if (!reviewDestination) return;
    if (
      reviewDestination.account !== accountRef.current ||
      reviewDestination.paper_id !== paperId ||
      reviewDestination.branch !== branch
    ) {
      setReviewDestination(null);
    } else if (record) {
      selectConflict(reviewDestination.id);
      setReviewDestination(null);
    }
  }, [reviewDestination, paperId, branch, record]);
  useEffect(() => {
    if (
      !session?.user ||
      papersAccount !== session.user.username ||
      !initialConflictLink.current
    )
      return;
    let live = true;
    const search = initialConflictLink.current;
    initialConflictLink.current = "";
    selectConflict("");
    try {
      const link = readConflictLink(search);
      if (link)
        void openConflict(link).catch((problem) => {
          if (live) setConflictLinkError(problem.message);
        });
    } catch (problem) {
      setConflictLinkError((problem as Error).message);
    }
    return () => {
      live = false;
    };
  }, [papersAccount, session?.user?.username]);
  async function contentRequest<T>(
    path: string,
    method = "GET",
    body?: unknown,
    key?: string,
  ): Promise<T> {
    const view = paperRef.current,
      account = accountRef.current;
    try {
      return await api<T>(path, method, body, key);
    } catch (problem) {
      const review = (problem as { conflict_review?: string }).conflict_review;
      if (review && view === paperRef.current && account === accountRef.current)
        selectConflict(review);
      throw problem;
    }
  }
  async function sessionLoad() {
    const s = await api<Session>("session/");
    csrf = s.csrf;
    setSession(s);
  }
  async function list() {
    const account = accountRef.current;
    const p = await api<Paper[]>("papers/");
    if (!account || account !== accountRef.current) return p;
    setPapers(p);
    setPapersAccount(account);
    setPaperId((old) =>
      p.some((item) => item.id === old) ? old : p[0]?.id || "",
    );
    return p;
  }
  useEffect(() => {
    sessionLoad().catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    if (session?.user) void list().catch((e) => setError(e.message));
  }, [session?.user?.username]);
  async function load(
    id = paperId,
    commit = selected,
    selectedBranch = branch,
    quiet = false,
  ) {
    if (!id) return;
    const gen = ++generation.current;
    if (!quiet) setBusy(true);
    try {
      const r = await api<Commit>(
        `papers/${id}/?branch=${encodeURIComponent(selectedBranch)}${commit ? "&commit=" + commit : ""}`,
      );
      const [bs, ps, people, comments] = await Promise.all([
        api<Branch[]>(`papers/${id}/branches/`),
        api<Proposal[]>(`papers/${id}/merges/`),
        api<Recipient[]>(`papers/${id}/participants/`),
        api<DiscussionData>(
          `papers/${id}/discussions/?branch=${encodeURIComponent(selectedBranch)}&commit=${r.id}`,
        ),
      ]);
      const hs: Commit[] = [];
      let cursor: number | null = 0;
      do {
        const h: { items: Commit[]; next: number | null } = await api(
          `papers/${id}/history/?after=${cursor}`,
        );
        hs.push(...h.items);
        cursor = h.next;
      } while (cursor !== null);
      if (gen === generation.current) {
        setRecord(r);
        setHistory(hs.reverse());
        setBranches(bs);
        setProposals(ps);
        setParticipants(people);
        setDiscussionData(comments);
        setDiscussionError("");
        setNewer(false);
      }
    } catch (e) {
      if (gen === generation.current) setError((e as Error).message);
    } finally {
      if (!quiet && gen === generation.current && !saving.current)
        setBusy(false);
    }
  }
  useEffect(() => {
    setRecord(null);
    setDiscussionData(null);
    setHistory([]);
    setTarget(tabTarget(tab));
    setError("");
    void load(paperId, selected, branch);
    return () => {
      generation.current++;
    };
  }, [paperId, selected, branch]);
  useEffect(() => {
    if (!paperId || !record) return;
    let live = true;
    const timer = setInterval(() => {
      api<{ items: Commit[] }>(
        `papers/${paperId}/history/?after=${history[0]?.sequence || record.sequence}`,
      )
        .then((h) => {
          if (live && h.items.length) setNewer(true);
        })
        .catch(() => {});
    }, 10000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [paperId, record?.id, history[0]?.sequence]);
  useEffect(() => {
    if (!paperId || !session?.user) return;
    let live = true,
      pending = false;
    setSyncUnavailable(false);
    const timer = setInterval(async () => {
      if (pending) return;
      pending = true;
      try {
        const result = await api<Branch[]>(`papers/${paperId}/branches/`);
        if (live) {
          setBranches(result);
          setSyncUnavailable(false);
          const current = refreshState.current;
          const newest = result.find((b) => b.name === current.branch);
          if (
            newest &&
            current.record &&
            newest.head !== current.record.id &&
            current.paperId === paperId
          ) {
            if (
              !current.selected &&
              !current.branch.startsWith("review/") &&
              !current.editing &&
              !current.modal &&
              !current.busy &&
              !saving.current &&
              !getChatDraft()
            ) {
              await load(paperId, "", current.branch, true);
            } else setNewer(true);
          }
        }
      } catch {
        if (live) setSyncUnavailable(true);
      } finally {
        pending = false;
      }
    }, 3000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [paperId, session?.user?.username, record?.id]);
  useEffect(() => {
    if (!paperId || !record || !session?.user) return;
    let live = true,
      pending = false;
    const timer = setInterval(async () => {
      if (pending || commenting.current) return;
      pending = true;
      try {
        const result = await api<DiscussionData>(
          `papers/${paperId}/discussions/?branch=${encodeURIComponent(branch)}&commit=${record.id}`,
        );
        if (live) {
          setDiscussionData((current) =>
            !current || result.revision >= current.revision ? result : current,
          );
          setDiscussionError("");
        }
      } catch (problem) {
        if (live)
          setDiscussionError(
            "Comments could not be refreshed. " + (problem as Error).message,
          );
      } finally {
        pending = false;
      }
    }, 3000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [paperId, branch, record?.id, session?.user?.username]);
  async function saveDiscussion(command: Command) {
    if (!record || commenting.current)
      throw new Error("A comment save is already in progress");
    commenting.current = true;
    setDiscussionBusy(true);
    setDiscussionError("");
    const view = paperRef.current,
      account = accountRef.current;
    const body = { branch, commit_id: record.id, command };
    const signature = JSON.stringify({ paperId, account, ...body });
    if (commentRetry.current?.signature !== signature)
      commentRetry.current = { signature, key: crypto.randomUUID() };
    try {
      const result = await api<{
        discussion: DiscussionData;
        event: { thread: Thread };
      }>(
        `papers/${paperId}/discussions/`,
        "POST",
        body,
        commentRetry.current.key,
      );
      if (view === paperRef.current && account === accountRef.current) {
        setDiscussionData(result.discussion);
        if (command.type === "comment" && command.anchor)
          focusPaperThread(result.event.thread.id);
      }
      commentRetry.current = null;
    } catch (problem) {
      if (view === paperRef.current && account === accountRef.current)
        setDiscussionError((problem as Error).message);
      throw problem;
    } finally {
      commenting.current = false;
      setDiscussionBusy(false);
    }
  }
  async function save(
    command: Command,
    note: string,
    expected?: string,
    uploads?: EvidenceUpload[],
  ) {
    if (!record || saving.current)
      throw new Error("A save is already in progress");
    if (selected || branch.startsWith("review/"))
      throw new Error("Choose a current working branch before saving changes");
    saving.current = true;
    setBusy(true);
    setError("");
    const id = paperId;
    const currentView = paperRef.current;
    try {
      const signature = JSON.stringify({
        id,
        branch,
        command,
        note,
        expected,
        uploads,
      });
      if (retry.current?.signature !== signature)
        retry.current = { signature, key: crypto.randomUUID() };
      await contentRequest(
        `papers/${id}/${uploads ? "experiments" : "changes"}/`,
        "POST",
        {
          expected_head: expected || record.id,
          branch,
          note,
          ...(uploads ? { experiment: command, uploads } : { command }),
        },
        retry.current.key,
      );
      if (currentView === paperRef.current) {
        await load(id, "", branch);
        await list();
      }
      retry.current = null;
    } catch (e) {
      setError((e as Error).message);
      throw e;
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }
  const role = papers.find((p) => p.id === paperId)?.role,
    reviewDraft =
      branch.startsWith("review/") || !!record?.branch.startsWith("review/"),
    historical = !!selected || reviewDraft,
    protectedMaster = branch === "master" && !session?.user?.root,
    readonly = historical || busy || protectedMaster,
    canEdit = role === "owner" || role === "editor",
    currentBranch = branches.find((item) => item.name === branch),
    canWrite = canEdit && currentBranch?.can_edit === true;
  const state = record?.state,
    sectionTabs = orderedTabs(state?.tabs),
    currentTab = visibleTab(tab, state?.tabs),
    section = currentTab.startsWith("section:")
      ? state?.tabs?.[currentTab.slice(8)]
      : undefined,
    tabLabel = section?.title || currentTab,
    threads = Object.values(
      discussionData?.paper_id === paperId &&
        discussionData.branch === branch &&
        discussionData.commit_id === record?.id
        ? discussionData.threads
        : {},
    )
      .filter((t) => !t.deleted)
      .sort((a, b) =>
        (a.comments[0]?.created_at || "").localeCompare(
          b.comments[0]?.created_at || "",
        ),
      ),
    experiments = Object.values(state?.experiments || {})
      .filter((e) => !e.deleted)
      .sort(
        (a, b) => (a.number || 0) - (b.number || 0) || a.id.localeCompare(b.id),
      ),
    pending = pendingCount;
  const paperWide = currentTab === "Pending" || currentTab === "Chat";
  const focused =
    focusedDiscussion?.paper === paperId && focusedDiscussion.branch === branch
      ? focusedDiscussion
      : undefined;
  const anchorView = [paperId, branch, record?.id].join("|");
  const [viewedPaperPage, setViewedPaperPage] = useState<{
    view: string;
    page: number;
  }>();
  const currentPaperPage =
    viewedPaperPage?.view === anchorView ? viewedPaperPage.page : 1;
  const selectedAnchor =
    anchorDraft?.view === anchorView ? anchorDraft : undefined;
  const picking = reattach?.view === anchorView ? reattach : undefined;
  const placements =
    anchorPlacements?.view === anchorView ? anchorPlacements.values : {};
  const anchorNumbers = Object.fromEntries(
    threads
      .filter((t) => t.target.kind === "paper" && t.anchor)
      .map((t, index) => [t.id, index + 1]),
  );
  useEffect(() => {
    setAnchorDraft(undefined);
    setReattach(undefined);
  }, [anchorView]);
  const paperCommentsVisible =
    showPaperComments ||
    focused?.target.kind === "paper" ||
    !!selectedAnchor ||
    !!picking;
  function focusPaperThread(
    id: string,
    destination: "paper" | "discussion" = "discussion",
  ) {
    setFocusedDiscussion({
      paper: paperId,
      branch,
      id,
      target: { kind: "paper", id: "paper" },
      request: ++navigationSequence.current,
      destination,
    });
  }
  function openAnchor(thread: Thread, original: boolean) {
    if (!thread.anchor || !record) return;
    const anchor = thread.anchor,
      page = original ? anchor.page : placements[thread.id]?.page;
    if (!page) return;
    const commit = original ? anchor.commit_id : record.id;
    if (original) setSelected(commit === currentBranch?.head ? "" : commit);
    setPaperNavigation({
      paperId,
      branch,
      commit,
      page,
      exact: true,
      request: ++navigationSequence.current,
    });
    focusPaperThread(thread.id, "paper");
    document.querySelector(".document")?.scrollIntoView({ block: "start" });
  }
  function beginReattach(thread: Thread) {
    setAnchorDraft(undefined);
    setReattach({ view: anchorView, id: thread.id, version: thread.version });
    focusPaperThread(thread.id, "paper");
    document.querySelector(".pdf")?.scrollIntoView({ block: "start" });
  }
  function openPendingComment(item: PendingItem) {
    if (item.source === "room" && item.room_id) {
      setRoomDestination({
        roomId: item.room_id,
        commentId: item.comment_id,
        messageId: item.message_id,
        threadId: item.thread_id,
        request: Date.now(),
      });
      setTab("Chat");
      return;
    }
    if (!item.target || !item.branch || !item.thread_id) return;
    setBranch(item.branch);
    const head = branches.find((b) => b.name === item.branch)?.head;
    setSelected(item.origin_commit === head ? "" : item.origin_commit || "");
    setTarget(item.target);
    setFocusedDiscussion({
      paper: paperId,
      branch: item.branch,
      id: item.thread_id,
      target: item.target,
      request: ++navigationSequence.current,
      destination: item.anchor ? "paper" : "discussion",
    });
    if (item.anchor)
      setPaperNavigation({
        paperId,
        branch: item.branch,
        commit: item.anchor.commit_id,
        page: item.anchor.page,
        exact: true,
        request: ++navigationSequence.current,
      });
    setTab(
      item.target.kind === "task" ? "History" : discussionTab(item.target),
    );
  }
  function inspect(b: string, c: string) {
    setPaperNavigation(undefined);
    setBranch(b);
    setSelected(c);
    setTab("Paper");
  }
  const mergePanel = !historical && (
    <MergePanel
      key={paperId}
      paperId={paperId}
      branch={branch}
      branches={branches}
      proposals={proposals}
      request={api}
      owner={canEdit}
      editor={canEdit}
      root={!!session?.user?.root}
      openMerge={() => setMergeRequested((value) => value + 1)}
      refresh={() => load()}
      inspect={inspect}
      merged={(b) => {
        setBranch(b);
        setSelected("");
        void load(paperId, "", b);
        void list();
      }}
      requestedReview={
        legacyDestination?.paper === paperId ? legacyDestination : undefined
      }
      pendingOnly={currentTab === "Pending"}
    />
  );
  function switchPaper(id: string) {
    setSelected("");
    setBranch("master");
    setPaperId(id);
    setTab("Paper");
    setModal("");
  }
  function navigateTab(next: string) {
    setPendingDestination(undefined);
    window.history.replaceState(
      null,
      "",
      clearPendingLocation(window.location.href),
    );
    setFocusedDiscussion(undefined);
    setRoomDestination(undefined);
    setPaperNavigation(undefined);
    setFocusedExperiment(null);
    setTab(next);
    setTarget(tabTarget(next));
  }
  function openPaperSection(section: SectionTab) {
    if (!record) return;
    const destination = paperDestination(
      section,
      record.id,
      state?.manuscript?.sha256,
    );
    if (!destination) return;
    setPaperNavigation({
      ...destination,
      paperId,
      branch,
      exact: true,
      request: ++navigationSequence.current,
    });
    if (destination.stale) setSelected(destination.commit);
    setTab("Paper");
    setTarget({ kind: "paper", id: "paper" });
  }
  function openExperiment(id: string, sectionId?: string) {
    navigateTab(sectionId ? "section:" + sectionId : "Experiments");
    setFocusedExperiment({
      id,
      view: paperRef.current,
      request: ++navigationSequence.current,
    });
  }
  useEffect(() => {
    if (
      !record ||
      !focusedExperiment ||
      focusedExperiment.view !== paperRef.current
    )
      return;
    const element = document.querySelector<HTMLElement>(
      `[data-experiment-id="${focusedExperiment.id}"]`,
    );
    element?.scrollIntoView({ behavior: "smooth", block: "start" });
    element?.focus({ preventScroll: true });
  }, [focusedExperiment, currentTab, record?.id]);
  function discussion(at: Target) {
    return (
      <Discussion
        key={[paperId, branch, selected, at.kind, at.id].join("|")}
        focusedThread={focused?.id}
        focusRequest={focused?.request}
        scrollToThread={focused?.destination !== "paper"}
        pageScope={
          at.kind === "paper" && state?.manuscript
            ? { page: currentPaperPage, placements }
            : undefined
        }
        hideComposer={at.kind === "paper" && !!selectedAnchor}
        anchorNote={
          at.kind === "paper"
            ? (thread) => (
                <AnchorNote
                  thread={thread}
                  number={anchorNumbers[thread.id]}
                  placement={placements[thread.id]}
                  disabled={busy || discussionBusy || !!selectedAnchor}
                  open={(original) => openAnchor(thread, original)}
                  reattach={() => beginReattach(thread)}
                />
              )
            : undefined
        }
        threads={threads.filter(
          (thread) =>
            thread.target.kind === at.kind && thread.target.id === at.id,
        )}
        readonly={busy || discussionBusy}
        root={!!session?.user?.root}
        save={saveDiscussion}
        target={at}
        participants={participants}
        version={state?.manuscript?.sha256 || null}
        commitId={record!.id}
        showResolved={
          currentTab === "Paper"
            ? preferences.values.showResolvedPaperComments
            : preferences.values.showResolvedExperimentComments
        }
        inspectCommit={(id) => inspect(branch, id)}
      />
    );
  }
  function commentVisibilityControl(
    name: "showPaperComments" | "showExperimentComments",
  ) {
    const resolvedName =
      name === "showPaperComments"
        ? "showResolvedPaperComments"
        : "showResolvedExperimentComments";
    return (
      <div className="page-comment-controls">
        <label className="checkbox-label page-comment-preference">
          <input
            type="checkbox"
            aria-label={
              name === "showPaperComments"
                ? "Show paper comments"
                : "Show experiment comments"
            }
            checked={preferences.values[name]}
            disabled={
              preferences.saving ||
              (name === "showPaperComments" && (!!selectedAnchor || !!picking))
            }
            onChange={(e) => {
              if (name === "showPaperComments" && !e.target.checked)
                setFocusedDiscussion(undefined);
              void preferences.update(name, e.target.checked);
            }}
          />
          Show comments
        </label>
        <label className="checkbox-label page-comment-preference">
          <input
            type="checkbox"
            checked={preferences.values[resolvedName]}
            disabled={preferences.saving}
            onChange={(e) =>
              void preferences.update(resolvedName, e.target.checked)
            }
          />
          Show resolved comments
        </label>
      </div>
    );
  }
  function pageDiscussion() {
    const at = tabTarget(currentTab);
    return (
      <aside
        className="card tab-discussion"
        aria-label={`${tabLabel} discussion`}
      >
        <div className="section-heading">
          <h3>{tabLabel} discussion</h3>
        </div>
        {!showExperimentComments &&
        (target.kind === "experiment" || target.kind === "task") ? (
          <button onClick={() => setTarget(at)}>
            <MessageSquare size={16} />
            Discuss this tab
          </button>
        ) : (
          discussion(at)
        )}
      </aside>
    );
  }
  if (!session || (session.user && !preferences.ready))
    return (
      <div className="login">
        <h1>Papertrail</h1>
        <p>{preferences.error || error || "Opening your workspace…"}</p>
        {preferences.error && (
          <button onClick={() => void preferences.reload()}>
            Retry preferences
          </button>
        )}
      </div>
    );
  if (!session.user)
    return (
      <div className="login">
        <div className="login-card">
          <div className="brand">
            <BookOpen /> Papertrail
          </div>
          <h1>
            A shared record.
            <br />A clearer review.
          </h1>
          <p>Sign in to your private research workspace.</p>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              setBusy(true);
              try {
                await api("login/", "POST", Object.fromEntries(f));
                await sessionLoad();
                setError("");
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            <label>
              Username
              <input
                name="username"
                autoComplete="username"
                defaultValue={session.demo_login?.username || ""}
                required
              />
            </label>
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                defaultValue={session.demo_login?.password || ""}
                required
              />
            </label>
            <button className="primary" disabled={busy}>
              Sign in <ArrowUpRight size={16} />
            </button>
          </form>
          {session.demo_login && (
            <small>Demo account filled in — click Sign in to explore.</small>
          )}
          <small>
            {session.local_preview
              ? "Local demonstration · synthetic papers only"
              : "Private research workspace"}
          </small>
        </div>
      </div>
    );
  return (
    <div className="app">
      <PresencePulse request={api} />
      <aside className="sidebar">
        <button
          className="brand brand-home"
          aria-label="Papertrail · Paper home"
          onClick={() => navigateTab("Paper")}
        >
          <BookOpen size={25} /> Papertrail <span>α</span>
        </button>
        <div className="workspace-label">RESEARCH WORKSPACE</div>
        <label className="sr-only" htmlFor="paper-switch">
          Selected paper
        </label>
        <select
          id="paper-switch"
          value={paperId}
          disabled={busy || !!modal}
          onChange={(e) => switchPaper(e.target.value)}
        >
          <option value="" disabled>
            Select a paper
          </option>
          {papers.map((p) => (
            <option key={p.id} value={p.id}>
              #{p.number} · {p.title}
            </option>
          ))}
        </select>
        {session.user.root && (
          <button className="new-paper" onClick={() => setModal("Add paper")}>
            <Plus size={16} /> Add paper
          </button>
        )}
        <nav>
          {[
            [BookOpen, "Paper"],
            [FlaskConical, "Experiments"],
            [ListTodo, "Pending"],
            [MessageSquare, "Chat"],
            [History, "History"],
          ].map(([Icon, label]) => {
            const I = Icon as typeof BookOpen;
            return (
              <React.Fragment key={String(label)}>
                <button
                  className={currentTab === label ? "active" : ""}
                  onClick={() => navigateTab(String(label))}
                >
                  <I size={19} />
                  {String(label)}
                  {label === "Pending" && <span>{pending}</span>}
                </button>
                {label === "Experiments" && state && (
                  <>
                    <ExperimentTree
                      key={
                        paperId +
                        "|" +
                        branch +
                        "|" +
                        selected +
                        "|" +
                        session.user?.username
                      }
                      sections={sectionTabs}
                      experiments={experiments}
                      selected={section?.id}
                      focused={
                        focusedExperiment?.view === paperRef.current
                          ? focusedExperiment.id
                          : ""
                      }
                      openSection={(id) => navigateTab("section:" + id)}
                      openExperiment={openExperiment}
                      openAll={() => navigateTab("Experiments")}
                    />
                    {canWrite && !historical && (
                      <button
                        className="add-section"
                        disabled={busy}
                        onClick={() => setModal("Add section")}
                      >
                        <Plus size={17} />
                        Add section
                      </button>
                    )}
                  </>
                )}
              </React.Fragment>
            );
          })}
        </nav>
        <div className="sidebar-note">
          <GitBranch size={16} />
          <div>
            <strong>Every change has a history</strong>
            <p>One shared workspace for your team and its agents.</p>
          </div>
        </div>
        <button
          className="account"
          aria-label="Account & agents · Preferences"
          onClick={() => setModal("Account & agents")}
        >
          <span className="avatar">{session.user.username[0]}</span>
          <div>
            <strong>{session.user.username}</strong>
            <small>Account & agents · Preferences</small>
          </div>
          <Settings size={17} />
        </button>
      </aside>
      <main>
        <header className="topbar">
          <span>
            Workspace <span className="slash">/</span> {tabLabel}
          </span>
          <div className="inline">
            <AgentApprovals
              key={"approvals-" + session.user.username}
              request={api}
              blocked={
                busy || !!modal || editing || comparing || !!activeConflict
              }
            />
            <StagingTools
              key={"staging-" + session.user.username}
              request={api}
              paperId={paperId}
              branch={branch}
              branches={branches}
              mergeRequested={mergeRequested}
              blocked={
                busy || !!modal || editing || comparing || !!activeConflict
              }
              autoCompile={preferences.values.autoCompile}
              setAutoCompile={(value) =>
                void preferences.update("autoCompile", value)
              }
              preferenceSaving={preferences.saving}
              renderPdf={(url) => (
                <Pdf
                  url={url}
                  continuousReading
                  preservePage
                  darkMode={darkMode}
                  originalColors={originalPaperColors}
                  setOriginalColors={setOriginalPaperColors}
                  downloadName={pdfDownloadName}
                  zoomPercent={preferences.values.pdfZoom}
                  setZoomPercent={(value) =>
                    void preferences.update("pdfZoom", value)
                  }
                  preferenceError={preferences.error}
                  preferenceSaving={preferences.saving}
                />
              )}
              pageCount={async (url) => {
                const task = pdfjs.getDocument({ url });
                const pdf = await task.promise;
                try {
                  return pdf.numPages;
                } finally {
                  await task.destroy();
                }
              }}
              published={async (id, destination) => {
                setPaperId(id);
                setBranch(destination);
                setSelected("");
                setTab("Paper");
                await load(id, "", destination);
                await list();
              }}
            />
            <ConflictInbox
              key={session.user.username}
              request={api}
              openReview={openConflict}
              blocked={
                busy ||
                !!modal ||
                editing ||
                comparing ||
                !!activeConflict ||
                !!reviewDestination
              }
            />
            <span
              className="private-badge"
              title="This workspace requires sign-in and paper membership. This label does not indicate Git repository visibility."
            >
              Private
            </span>
            {session.local_preview && (
              <span className="preview-badge">Local preview</span>
            )}
            <button
              className="icon"
              aria-label="Refresh workspace"
              disabled={busy || !!modal}
              onClick={() => void load()}
            >
              <RefreshCw size={16} />
            </button>
          </div>
        </header>
        <div className="page-heading">
          <div className="eyebrow">
            {state?.synthetic ? "SYNTHETIC DEMONSTRATION" : "PAPER WORKSPACE"}
          </div>
          <div className="title-line">
            <h1>{state?.title || "Your next paper starts here"}</h1>
            {state && canWrite && !historical && !paperWide && (
              <button className="subtle" onClick={() => setModal("Edit paper")}>
                Edit details
              </button>
            )}
          </div>
          <p>
            {state?.description ||
              "Create a paper to bring manuscripts, evidence, and discussions together."}
          </p>
          <div className="revision" hidden={paperWide}>
            <span>
              <GitBranch size={15} />
              <select
                aria-label="Workspace branch"
                value={branch}
                disabled={busy || !!modal}
                onChange={(e) => {
                  setSelected("");
                  setBranch(e.target.value);
                }}
              >
                {branches.map((b) => (
                  <option key={b.name} value={b.name}>
                    {b.review ? "Review " + b.name.slice(7, 15) : b.name}
                  </option>
                ))}
              </select>
            </span>
            <select
              aria-label="Workspace revision"
              value={selected}
              disabled={busy || !!modal}
              onChange={(e) => setSelected(e.target.value)}
            >
              <option value="">Current workspace</option>
              {history
                .filter((h) => record?.branch_history.includes(h.id))
                .map((h) => (
                  <option value={h.id} key={h.id}>
                    #{h.sequence} · {h.note}
                  </option>
                ))}
            </select>
            {record && <code>{record.id.slice(0, 8)}</code>}
            {currentBranch?.creator &&
              !currentBranch.review &&
              branch !== "master" && (
                <span className="branch-creator">
                  Branch creator: {commentAuthor(currentBranch.creator)}
                </span>
              )}
            {record && (
              <button onClick={() => setComparing(true)} disabled={busy}>
                <FileDiff size={15} /> Git diff
              </button>
            )}
            {record &&
              canEdit &&
              branches.filter((item) => !item.review).length > 1 && (
                <button
                  disabled={
                    busy || editing || comparing || !!modal || !!activeConflict
                  }
                  onClick={() => setMergeRequested((value) => value + 1)}
                >
                  <GitMerge size={15} /> Merge branches
                </button>
              )}
            {record && canEdit && !reviewDraft && (
              <button
                className="subtle"
                onClick={() => setModal("Create branch")}
              >
                Branch from this revision
              </button>
            )}
            {record && (
              <span className="muted">Saved {when(record.created_at)}</span>
            )}
          </div>
        </div>
        {preferences.error && !modal && !editing && (
          <div className="banner error" role="alert">
            {preferences.error}
          </div>
        )}
        {record && !paperWide && (
          <BranchSync
            branches={branches}
            branch={branch}
            unavailable={syncUnavailable}
            discussion={discussionData?.backup}
          />
        )}
        {conflictLinkError && (
          <div className="banner error" role="alert">
            Could not open conflict review: {conflictLinkError}
            <button onClick={() => setConflictLinkError("")}>Dismiss</button>
          </div>
        )}
        {reviewDestination && (
          <div className="banner" role="status">
            Opening the review’s paper and branch…
            <button onClick={() => setReviewDestination(null)}>Cancel</button>
          </div>
        )}
        {record && session?.user && (
          <ConflictReviews
            key={paperId + "|" + session.user.username}
            paperId={paperId}
            branch={branch}
            active={activeConflict}
            select={selectConflict}
            request={api}
            completed={async (destination) => {
              selectConflict("");
              setEditing(false);
              setModal("");
              setError("");
              setSelected("");
              setBranch(destination);
              await load(paperId, "", destination);
              await list();
            }}
            renderPdf={(url) => (
              <Pdf
                url={url}
                continuousReading
                preservePage
                darkMode={darkMode}
                originalColors={originalPaperColors}
                setOriginalColors={setOriginalPaperColors}
                downloadName={pdfDownloadName}
                zoomPercent={preferences.values.pdfZoom}
                setZoomPercent={(value) =>
                  void preferences.update("pdfZoom", value)
                }
                preferenceError={preferences.error}
                preferenceSaving={preferences.saving}
              />
            )}
          />
        )}
        {discussionError && (
          <div className="banner error" role="alert">
            {discussionError}
          </div>
        )}
        {error && (
          <div className="banner error" role="alert">
            {error}
            <button onClick={() => void load()}>Refresh snapshot</button>
          </div>
        )}
        {historical && !paperWide && (
          <div className="banner">
            {reviewDraft
              ? "Merge draft preview. Unresolved choices are provisional; this is not a completed merge."
              : "Viewing historical paper content. You can comment on this revision."}
            <button
              onClick={() => {
                setSelected("");
                if (branch.startsWith("review/")) setBranch("master");
              }}
            >
              Return to current
            </button>
          </div>
        )}
        {newer && (
          <div className="banner">
            New workspace activity is available.
            <button
              onClick={() => {
                setSelected("");
                void load(paperId, "");
              }}
            >
              Load latest
            </button>
          </div>
        )}
        {protectedMaster && !historical && !paperWide && (
          <div className="banner protected-master">
            <GitBranch size={17} />
            <span>
              Root and root's authorized agents publish content on master. Every
              paper participant can comment here; use a working branch for your
              content edits.
            </span>
            {canEdit && (
              <button onClick={() => setEditing(true)}>
                Edit on a working branch
              </button>
            )}
            {canEdit && (
              <button onClick={() => setModal("Create branch")}>
                Create working branch
              </button>
            )}
          </div>
        )}
        {!historical &&
          !paperWide &&
          !protectedMaster &&
          branch !== "master" &&
          !reviewDraft &&
          currentBranch &&
          !canWrite && (
            <div className="banner">
              <span>
                Content changes belong to this branch's human owner and their
                authorized agents. You can add comments and replies.
              </span>
              {canEdit && (
                <button onClick={() => setModal("Create branch")}>
                  Create your own branch
                </button>
              )}
            </div>
          )}
        {!paperId ? (
          <Empty
            title={
              session.user.root ? "Add your first paper" : "No papers available"
            }
          >
            {session.user.root ? (
              <button className="primary" onClick={() => setModal("Add paper")}>
                Add paper
              </button>
            ) : (
              "Ask root to add a paper and invite you."
            )}
          </Empty>
        ) : !state ? (
          <Empty title="Loading workspace">
            Reading the selected revision…
          </Empty>
        ) : (
          <div
            className={
              "content " +
              (currentTab === "Paper"
                ? paperCommentsVisible
                  ? "paper-layout"
                  : "paper-layout paper-without-comments"
                : "")
            }
          >
            {currentTab === "Paper" && (
              <>
                <section className="document">
                  <div className="section-heading">
                    <div>
                      <h2>
                        {currentPaper?.number
                          ? `Paper #${currentPaper.number}`
                          : "Paper"}
                      </h2>
                      <small>
                        {state.manuscript
                          ? pdfDownloadName
                          : "No manuscript attached"}
                      </small>
                      {commentVisibilityControl("showPaperComments")}
                    </div>
                    {canEdit && !reviewDraft && (
                      <div className="editor-actions">
                        <button
                          className="primary"
                          onClick={() => {
                            setSelected("");
                            setEditing(true);
                          }}
                        >
                          <Pencil size={15} />
                          {historical ? "Edit current paper" : "Edit paper"}
                        </button>
                        {canWrite && !historical && (
                          <button onClick={() => setModal("Upload manuscript")}>
                            <Upload size={15} /> Upload revision
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                  {state.manuscript ? (
                    <Pdf
                      url={`/api/papers/${paperId}/artifacts/${state.manuscript.sha256}/`}
                      pageChanged={(page) =>
                        setViewedPaperPage((current) =>
                          current?.view === anchorView && current.page === page
                            ? current
                            : { view: anchorView, page },
                        )
                      }
                      navigation={
                        paperNavigation?.paperId === paperId &&
                        paperNavigation.branch === branch &&
                        paperNavigation.commit === record?.id
                          ? paperNavigation
                          : undefined
                      }
                      darkMode={darkMode}
                      originalColors={originalPaperColors}
                      setOriginalColors={setOriginalPaperColors}
                      downloadName={pdfDownloadName}
                      zoomPercent={preferences.values.pdfZoom}
                      setZoomPercent={(value) =>
                        void preferences.update("pdfZoom", value)
                      }
                      preferenceError={preferences.error}
                      preferenceSaving={preferences.saving}
                      annotations={{
                        context: anchorView,
                        numbers: anchorNumbers,
                        threads: threads.filter(
                          (t) =>
                            t.target.kind === "paper" &&
                            (!t.resolved ||
                              preferences.values.showResolvedPaperComments),
                        ),
                        version: state.manuscript.sha256,
                        visible: paperCommentsVisible,
                        focused: focused?.id,
                        focusRequest: focused?.request,
                        scrollToPaper:
                          focused?.destination === "paper" && !picking,
                        busy: busy || discussionBusy || !!selectedAnchor,
                        reattaching: !!picking,
                        select: (anchor) => {
                          setAnchorDraft({
                            view: anchorView,
                            anchor,
                            thread: picking,
                          });
                          requestAnimationFrame(() =>
                            document
                              .querySelector(".anchor-composer")
                              ?.scrollIntoView({ block: "center" }),
                          );
                        },
                        focus: focusPaperThread,
                        placements: (values) =>
                          setAnchorPlacements({ view: anchorView, values }),
                        cancelReattach: () => {
                          setReattach(undefined);
                          setAnchorDraft(undefined);
                        },
                      }}
                    />
                  ) : (
                    <Empty title="A place for your manuscript">
                      Attach a PDF whenever you are ready. Discussions and tasks
                      work without one.
                    </Empty>
                  )}
                </section>
                {paperCommentsVisible && (
                  <aside className="discussion" aria-label="Paper discussion">
                    {selectedAnchor && (
                      <AnchorComment
                        key={JSON.stringify(selectedAnchor)}
                        anchor={selectedAnchor.anchor}
                        thread={selectedAnchor.thread}
                        participants={participants}
                        busy={busy || discussionBusy}
                        save={saveDiscussion}
                        cancel={() => {
                          setAnchorDraft(undefined);
                          setReattach(undefined);
                        }}
                      />
                    )}
                    {discussion({ kind: "paper", id: "paper" })}
                  </aside>
                )}
              </>
            )}
            {(currentTab === "Experiments" || section) && (
              <section>
                <div className="section-heading">
                  <div>
                    <h2>{section?.title || "Evidence & experiments"}</h2>
                    <p className="section-description">
                      {section?.description ||
                        (section
                          ? "Organize supporting evidence and discussion for this section."
                          : "Recorded results with explicit units, references, and run identifiers.")}
                    </p>
                    {section?.removed && (
                      <p className="banner">
                        This section was removed from navigation. Its
                        experiments and discussion are retained.
                      </p>
                    )}
                    {section?.paper_link && (
                      <div className="section-paper-destination">
                        <button onClick={() => openPaperSection(section)}>
                          <BookOpen size={15} />
                          {section.paper_link.manuscript_sha256 ===
                          state.manuscript?.sha256
                            ? "Go to paper section"
                            : "View linked paper version"}
                        </button>
                        <small>
                          PDF page {section.paper_link.page}
                          {section.paper_link.manuscript_sha256 !==
                          state.manuscript?.sha256
                            ? " · Paper changed since this link was set. Edit the section to update it."
                            : ""}
                        </small>
                      </div>
                    )}
                    {commentVisibilityControl("showExperimentComments")}
                  </div>
                  {canWrite && !historical && !section?.removed && (
                    <div className="editor-actions">
                      {section && (
                        <>
                          <button
                            disabled={busy}
                            onClick={() => setModal("Link experiments")}
                          >
                            Link experiments
                          </button>
                          <button
                            disabled={busy}
                            onClick={() => setModal("Remove section")}
                          >
                            Remove section
                          </button>
                          <button
                            disabled={busy}
                            onClick={() => setModal("Edit section")}
                          >
                            <Pencil size={15} />
                            Edit section
                          </button>
                          <button
                            aria-label="Move section up"
                            disabled={busy || sectionTabs[0]?.id === section.id}
                            onClick={() =>
                              void save(
                                {
                                  type: "tab_order",
                                  ids: moveTab(sectionTabs, section.id, -1),
                                },
                                "Moved section tab earlier",
                              ).catch(() => {})
                            }
                          >
                            <ArrowUp size={16} />
                          </button>
                          <button
                            aria-label="Move section down"
                            disabled={
                              busy || sectionTabs.at(-1)?.id === section.id
                            }
                            onClick={() =>
                              void save(
                                {
                                  type: "tab_order",
                                  ids: moveTab(sectionTabs, section.id, 1),
                                },
                                "Moved section tab later",
                              ).catch(() => {})
                            }
                          >
                            <ArrowDown size={16} />
                          </button>
                        </>
                      )}
                      <button
                        className="primary"
                        disabled={busy}
                        onClick={() => {
                          setExperimentId("");
                          setModal("Add experiment");
                        }}
                      >
                        <Plus size={16} />
                        Add experiment
                      </button>
                    </div>
                  )}
                </div>
                {!section &&
                  Object.values(state.tabs || {}).some(
                    (item) => item.removed,
                  ) && (
                    <details className="removed-sections">
                      <summary>Removed sections</summary>
                      <p>
                        Earlier section discussions and experiment associations
                        remain available.
                      </p>
                      {Object.values(state.tabs || {})
                        .filter((item) => item.removed)
                        .map((item) => (
                          <button
                            key={item.id}
                            onClick={() => navigateTab("section:" + item.id)}
                          >
                            {item.title}
                          </button>
                        ))}
                    </details>
                  )}
                {!experiments.some(
                  (ex) => !section || ex.tab_ids?.includes(section.id),
                ) ? (
                  <Empty title="No experiments yet">
                    {section
                      ? "Add an experiment here, or edit an existing experiment to link it to this section."
                      : "This paper can remain narrative-only, or you can add structured evidence."}
                  </Empty>
                ) : (
                  experiments
                    .filter(
                      (ex) => !section || ex.tab_ids?.includes(section.id),
                    )
                    .map((ex) => (
                      <ExperimentCard
                        key={ex.id}
                        paperId={paperId}
                        experiment={ex}
                        tabs={sectionTabs}
                        editable={canWrite && !readonly}
                        edit={() => {
                          setExperimentId(ex.id);
                          setModal("Edit experiment");
                        }}
                        discuss={() =>
                          setTarget({ kind: "experiment", id: ex.id })
                        }
                        discussion={
                          showExperimentComments ||
                          (target.kind === "experiment" && target.id === ex.id)
                            ? discussion({ kind: "experiment", id: ex.id })
                            : null
                        }
                        remove={
                          session.user?.root && canWrite && !readonly
                            ? () => {
                                const reason = window.prompt(
                                  "Reason for deleting this experiment (retained in history):",
                                );
                                if (reason)
                                  void save(
                                    {
                                      type: "delete",
                                      kind: "experiment",
                                      id: ex.id,
                                      reason,
                                    },
                                    reason,
                                  ).catch(() => {});
                              }
                            : undefined
                        }
                      />
                    ))
                )}
                {pageDiscussion()}
              </section>
            )}
            {currentTab === "Pending" && (
              <>
                <Pending
                  key={paperId + session.user.username}
                  focus={
                    pendingDestination?.paper === paperId
                      ? pendingDestination.focus
                      : ""
                  }
                  paperId={paperId}
                  request={api}
                  onCount={setPendingCount}
                  openComment={openPendingComment}
                  openLegacy={(item) => {
                    setBranch(item.branch || "master");
                    setSelected("");
                    setTab("History");
                    if (item.review_id)
                      setLegacyDestination({
                        paper: paperId,
                        id: item.review_id,
                        request: Date.now(),
                      });
                  }}
                />
                {focused?.target.kind === "tab" &&
                  focused.target.id === "pending" &&
                  discussion(focused.target)}
              </>
            )}
            {currentTab === "Chat" && (
              <General
                key={paperId + session.user.username}
                paperId={paperId}
                request={api}
                participants={participants}
                username={session.user.username}
                destination={roomDestination}
                hideResolved={
                  preferences.values.hideResolvedGeneralConversations
                }
                setHideResolved={(value) =>
                  void preferences.update(
                    "hideResolvedGeneralConversations",
                    value,
                  )
                }
                preferenceSaving={preferences.saving}
                preferenceError={preferences.error}
                changed={() => setPendingRefresh((v) => v + 1)}
              />
            )}
            {currentTab === "History" && (
              <section>
                <div className="section-heading">
                  <div>
                    <h2>A traceable research record</h2>
                    <p>
                      Every accepted change preserves the complete workspace.
                    </p>
                  </div>
                  <a className="button" href={`/api/papers/${paperId}/export/`}>
                    <Download size={16} /> Export history
                  </a>
                </div>
                {mergePanel}
                {focused?.target.kind === "task" && discussion(focused.target)}
                <HistoryGraph
                  records={history}
                  selected={record!.id}
                  checkout={inspect}
                  inspect={(b, c) => {
                    setBranch(b);
                    setSelected(c);
                  }}
                />
                {pageDiscussion()}
              </section>
            )}
          </div>
        )}
      </main>
      {paperId && session.user && (
        <Chat
          key={paperId + "|" + session.user.username}
          paperId={paperId}
          branch={branch}
          commit={record?.id || ""}
          username={session.user.username}
          request={api}
        />
      )}
      {comparing && record && (
        <CompareCommits
          key={paperId}
          paperId={paperId}
          records={history}
          branches={branches}
          initialBranch={branch}
          current={record}
          request={api}
          close={() => setComparing(false)}
          zoomPercent={preferences.values.pdfZoom}
          renderPdf={(url) => (
            <Pdf
              url={url}
              continuousReading
              preservePage
              darkMode={darkMode}
              originalColors={originalPaperColors}
              setOriginalColors={setOriginalPaperColors}
              zoomPercent={preferences.values.pdfZoom}
              setZoomPercent={(value) =>
                void preferences.update("pdfZoom", value)
              }
              preferenceSaving={preferences.saving}
              preferenceError={preferences.error}
              downloadName={pdfDownloadName}
            />
          )}
        />
      )}
      {editing && session.user && (
        <PaperEditor
          paperId={paperId}
          initialBranch={branch}
          branches={branches}
          root={session.user.root}
          username={session.user.username}
          autoCompile={preferences.values.autoCompile}
          setAutoCompile={(value) => {
            void preferences.update("autoCompile", value);
          }}
          preferenceSaving={preferences.saving}
          preferenceError={preferences.error}
          request={contentRequest}
          close={() => {
            setEditing(false);
            setTab("Paper");
            requestAnimationFrame(() =>
              document
                .querySelector(".document")
                ?.scrollIntoView({ block: "start" }),
            );
          }}
          renderPdf={(url, navigation, pageChanged) => (
            <Pdf
              url={url}
              navigation={navigation}
              pageChanged={pageChanged}
              continuousReading
              preservePage
              darkMode={darkMode}
              originalColors={originalPaperColors}
              setOriginalColors={setOriginalPaperColors}
              downloadName={pdfDownloadName}
              zoomPercent={preferences.values.pdfZoom}
              setZoomPercent={(value) =>
                void preferences.update("pdfZoom", value)
              }
              preferenceError={preferences.error}
              preferenceSaving={preferences.saving}
            />
          )}
          preview={async (body) => {
            const response = await fetch(
              `/api/papers/${paperId}/edit/preview/`,
              {
                method: "POST",
                credentials: "same-origin",
                headers: {
                  "Content-Type": "application/json",
                  "X-CSRFToken": csrf,
                },
                body: JSON.stringify(body),
              },
            );
            if (!response.ok) {
              const result = await response.json();
              throw new Error(result.detail || "Could not render the draft");
            }
            const result: { pdf_base64: string; source_map: SourcePage[] } =
              await response.json();
            const bytes = Uint8Array.from(atob(result.pdf_base64), (char) =>
              char.charCodeAt(0),
            );
            return {
              pdf: new Blob([bytes], { type: "application/pdf" }),
              sourceMap: result.source_map,
            };
          }}
          committed={async (r) => {
            setEditing(false);
            setBranch(r.branch);
            setSelected("");
            setTab("Paper");
            await load(paperId, "", r.branch);
            await list();
          }}
        />
      )}
      {modal && (
        <Modal title={modal} close={() => setModal("")}>
          {modal === "Add paper" && session.user.root ? (
            <AddPaperForm
              api={api}
              added={async (id) => {
                await list();
                switchPaper(id);
              }}
            />
          ) : modal === "Account & agents" ? (
            <Account
              root={session.user.root}
              username={session.user.username}
              displayName={session.user.name}
              papers={papers}
              addPaper={() => setModal("Add paper")}
              removedPaper={async (id) => {
                const remaining = await list();
                if (id === paperId) switchPaper(remaining[0]?.id || "");
              }}
              paperId={paperId}
              preferences={preferences}
              onError={setError}
              onLogout={async () => {
                await api("logout/", "POST", {});
                // Discard pending workspace loads and their busy state before
                // showing the next login form.
                generation.current++;
                accountRef.current = undefined;
                initialConflictLink.current = "";
                initialPendingLink.current = "";
                setReviewDestination(null);
                setPapersAccount("");
                setConflictLinkError("");
                selectConflict("");
                // A fresh session starts at Paper, without replaying an earlier
                // merge request when StagingTools mounts again.
                navigateTab("Paper");
                setMergeRequested(0);
                setLegacyDestination(undefined);
                setBusy(false);
                setPaperId("");
                setBranch("master");
                setSelected("");
                setRecord(null);
                setPapers([]);
                setModal("");
                await sessionLoad();
              }}
              onMembersChanged={async () => {
                const view = paperRef.current,
                  account = accountRef.current;
                const people = await api<Recipient[]>(
                  `papers/${paperId}/participants/`,
                );
                if (view === paperRef.current && account === accountRef.current)
                  setParticipants(people);
              }}
              onUpdated={sessionLoad}
            />
          ) : (modal === "Remove section" || modal === "Link experiments") &&
            record &&
            section ? (
            <SectionMembershipForm
              section={section}
              experiments={experiments}
              base={record.id}
              save={save}
              removing={modal === "Remove section"}
              close={() => {
                setModal("");
                if (modal === "Remove section") navigateTab("Experiments");
              }}
            />
          ) : (modal === "Add section" || modal === "Edit section") &&
            record ? (
            <SectionForm
              tab={modal === "Edit section" ? section : undefined}
              base={record.id}
              paperId={paperId}
              manuscript={state?.manuscript?.sha256}
              pageCount={async (url) => {
                const task = pdfjs.getDocument({ url });
                try {
                  return (await task.promise).numPages;
                } finally {
                  await task.destroy();
                }
              }}
              save={save}
              close={() => setModal("")}
            />
          ) : (modal === "Add experiment" || modal === "Edit experiment") &&
            record ? (
            <ExperimentForm
              paperId={paperId}
              request={api}
              branch={branch}
              experiment={
                modal === "Edit experiment"
                  ? state?.experiments[experimentId]
                  : undefined
              }
              tabs={sectionTabs}
              initialTab={section?.id}
              base={record.id}
              save={save}
              close={() => setModal("")}
            />
          ) : (
            <form
              className="editor-form"
              onSubmit={async (e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                setError("");
                setBusy(true);
                try {
                  if (modal === "Upload manuscript") {
                    f.append("expected_head", record!.id);
                    f.append("branch", branch);
                    await contentRequest(
                      `papers/${paperId}/manuscript/`,
                      "POST",
                      f,
                      crypto.randomUUID(),
                    );
                    await load();
                  } else if (modal === "Create branch") {
                    const body = {
                      name: f.get("name"),
                      base_commit: record!.id,
                      from_branch: branch,
                      expected_head: record!.current_head,
                      note: f.get("note"),
                    };
                    const signature = JSON.stringify({
                      paperId,
                      action: "fork",
                      body,
                    });
                    if (retry.current?.signature !== signature)
                      retry.current = { signature, key: crypto.randomUUID() };
                    const result = await api<Commit>(
                      `papers/${paperId}/branches/`,
                      "POST",
                      body,
                      retry.current.key,
                    );
                    retry.current = null;
                    setSelected("");
                    setBranch(result.branch);
                  } else if (modal === "Edit paper")
                    await save(
                      {
                        type: "metadata",
                        title: f.get("title"),
                        description: f.get("description"),
                      },
                      String(f.get("note")),
                    );
                  else if (modal === "Add task")
                    await save(
                      {
                        type: "task",
                        title: f.get("title"),
                        owner: f.get("owner"),
                      },
                      "Created a review task",
                    );
                  setModal("");
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {modal === "Create branch" && (
                <>
                  <p className="muted">
                    Start from {record?.id.slice(0, 8)} on {branch}. Later work
                    stays in its original history.
                  </p>
                  <label>
                    New branch name
                    <input
                      name="name"
                      required
                      maxLength={80}
                      placeholder="draft/sampling"
                    />
                  </label>
                  <label>
                    Branch purpose
                    <input name="note" required maxLength={1000} />
                  </label>
                </>
              )}
              {["Edit paper", "Add task"].includes(modal) && (
                <label>
                  Title
                  <input
                    name="title"
                    required
                    maxLength={240}
                    defaultValue={modal === "Edit paper" ? state?.title : ""}
                  />
                </label>
              )}
              {modal === "Edit paper" && (
                <label>
                  Description
                  <textarea
                    name="description"
                    maxLength={3000}
                    defaultValue={
                      modal === "Edit paper" ? state?.description : ""
                    }
                  />
                </label>
              )}
              {modal === "Add task" && (
                <label>
                  Owner
                  <input
                    name="owner"
                    defaultValue="Unassigned"
                    maxLength={100}
                  />
                </label>
              )}
              {modal === "Upload manuscript" && (
                <label>
                  Manuscript PDF (up to 12 MB)
                  <input
                    name="file"
                    type="file"
                    accept="application/pdf"
                    required
                  />
                </label>
              )}
              {["Edit paper", "Upload manuscript"].includes(modal) && (
                <label>
                  Change note
                  <input name="note" required maxLength={1000} />
                </label>
              )}
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
              <button className="primary" disabled={busy}>
                {busy ? "Saving…" : "Save to workspace"}
              </button>
            </form>
          )}
        </Modal>
      )}
    </div>
  );
}

function Account({
  root,
  username,
  displayName,
  papers,
  addPaper,
  removedPaper,
  paperId,
  preferences,
  onError,
  onLogout,
  onUpdated,
  onMembersChanged,
}: {
  root: boolean;
  username: string;
  displayName: string;
  papers: Paper[];
  addPaper: () => void;
  removedPaper: (id: string) => Promise<void>;
  paperId: string;
  preferences: ReturnType<typeof useAccountPreferences>;
  onError: (e: string) => void;
  onLogout: () => Promise<void>;
  onUpdated: () => Promise<void>;
  onMembersChanged: () => Promise<void>;
}) {
  const [agents, setAgents] = useState<
      {
        id: string;
        name: string;
        active: boolean;
        expires_at: string | null;
        revoked_at: string | null;
      }[]
    >([]),
    [token, setToken] = useState(""),
    [message, setMessage] = useState("");
  const [createdUser, setCreatedUser] = useState("");
  const [accountsRevision, setAccountsRevision] = useState(0);
  const [profileName, setProfileName] = useState(displayName);
  useEffect(() => {
    setProfileName(displayName);
  }, [displayName, username]);
  const [creatingAgent, setCreatingAgent] = useState(false);
  const creatingAgentRef = useRef(false);
  async function refresh() {
    setAgents(await api("agents/"));
  }
  useEffect(() => {
    void refresh().catch((e) => onError(e.message));
  }, []);
  async function act(fn: () => Promise<void>) {
    try {
      await fn();
    } catch (e) {
      setMessage((e as Error).message);
    }
  }
  return (
    <div className="account-settings">
      <section
        className="account-identity"
        aria-labelledby="account-identity-heading"
      >
        <h3 id="account-identity-heading">Account</h3>
        <p>
          <strong>{username}</strong>{" "}
          <span className="tag">
            {root ? "Root administrator" : "Standard user"}
          </span>
        </p>
        <p>
          {root
            ? "You manage user accounts and paper collaborators, as well as your own agents."
            : "You can create and manage your own agents. Root manages accounts, collaborators, adding papers from Git and repository SSH keys."}
        </p>
      </section>
      <SettingsTabs
        sections={[
          {
            id: "appearance",
            label: "Appearance",
            content: (
              <>
                <section
                  className="appearance-preferences"
                  aria-labelledby="preferences-heading"
                >
                  <h3 id="preferences-heading">Preferences</h3>
                  <div className="account-zoom">
                    <strong>PDF zoom</strong>
                    <ZoomControl
                      value={preferences.values.pdfZoom}
                      change={(value) =>
                        void preferences.update("pdfZoom", value)
                      }
                      disabled={preferences.saving || !preferences.ready}
                      label="PDF zoom preference"
                    />
                    <small>
                      Shared by paper, editor, draft and diff views. Enter
                      25–300% or use − / +.
                    </small>
                  </div>
                  <label>
                    Theme
                    <select
                      aria-label="Theme"
                      value={preferences.values.darkMode ? "dark" : "light"}
                      disabled={preferences.saving}
                      onChange={(e) =>
                        void preferences.update(
                          "darkMode",
                          e.target.value === "dark",
                        )
                      }
                    >
                      <option value="light">Light</option>
                      <option value="dark">Dark</option>
                    </select>
                  </label>
                  {(
                    [
                      ["showPaperComments", "Show paper comments"],
                      ["showExperimentComments", "Show experiment comments"],
                      [
                        "showResolvedPaperComments",
                        "Show resolved paper comments",
                      ],
                      [
                        "showResolvedExperimentComments",
                        "Show resolved experiment comments",
                      ],
                      [
                        "hideResolvedGeneralConversations",
                        "Hide resolved Chat requests",
                      ],
                      ["autoCompile", "Continuous LaTeX preview"],
                      ["originalPaperColors", "Original paper colors"],
                    ] as const
                  ).map(([name, label]) => (
                    <label key={name} className="checkbox-label">
                      <input
                        type="checkbox"
                        checked={preferences.values[name]}
                        disabled={preferences.saving}
                        onChange={(e) =>
                          void preferences.update(name, e.target.checked)
                        }
                      />
                      {label}
                    </label>
                  ))}
                  <p>
                    Saved to your account and restored when you sign in on any
                    device.
                  </p>
                  {preferences.saving && (
                    <small role="status">Saving preferences…</small>
                  )}
                  <small>
                    Paper comments and experiment comments can be shown
                    independently. Continuous preview compiles after 3 seconds
                    idle in the editor.
                  </small>
                  <small>
                    Dark mode uses soft white text on gray paper. Select
                    Original page colors in the reader when you need to inspect
                    a figure's colors.
                  </small>
                  {preferences.error && <p role="alert">{preferences.error}</p>}
                </section>
              </>
            ),
          },
          {
            id: "email",
            label: "Email",
            content: <EmailSettings request={api} preferences={preferences} />,
          },
          {
            id: "agents",
            label: "Agents",
            content: (
              <>
                <h3>Your agents</h3>
                <section className="card" aria-label="Remote MCP connection">
                  <h4>Connect an agent by URL</h4>
                  <p>
                    Use Model Context Protocol (MCP) over Streamable HTTP. The
                    agent can discover the paper tools and instructions without
                    a local Papertrail adapter.
                  </p>
                  <label>
                    MCP endpoint
                    <input readOnly value={`${window.location.origin}/mcp`} />
                  </label>
                  <button
                    onClick={() =>
                      void act(async () => {
                        await navigator.clipboard.writeText(
                          `${window.location.origin}/mcp`,
                        );
                        setMessage("MCP endpoint copied.");
                      })
                    }
                  >
                    Copy MCP URL
                  </button>
                  <p className="muted">
                    Configure the client to send Authorization: Bearer
                    &lt;agent-token&gt; with every request. Use a token below
                    and start with papertrail_overview. Its saved permissions
                    and human review rules still apply. Website chat also needs
                    the local chat worker running.
                  </p>
                </section>
                <p>
                  Create agents for your account and choose when their tokens
                  expire. Each agent acts within your access to its assigned
                  papers.
                </p>
                {agents.map((a) => (
                  <div className="agent-row" key={a.id}>
                    <Bot size={19} />
                    <div>
                      <strong>{a.name}</strong>
                      <small>
                        {a.active
                          ? a.expires_at === null
                            ? "Never expires"
                            : (new Date(a.expires_at).getTime() <= Date.now()
                                ? "Expired "
                                : "Expires ") + when(a.expires_at)
                          : a.revoked_at
                            ? "Revoked " + when(a.revoked_at)
                            : "Revoked · date not recorded"}
                      </small>
                    </div>
                    {a.active && (
                      <>
                        <AgentReplyPreferences id={a.id} request={api} />
                        <AgentPermissions id={a.id} request={api} />
                      </>
                    )}
                    {a.active && (
                      <button
                        onClick={() =>
                          void act(async () => {
                            await api(`agents/${a.id}/revoke/`, "POST", {});
                            await refresh();
                          })
                        }
                      >
                        Revoke
                      </button>
                    )}
                  </div>
                ))}
                {agents.some((a) => !a.active) && (
                  <p className="muted">
                    Showing up to three most recently revoked tokens. Older
                    records are retained.
                  </p>
                )}
                {paperId && (
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (creatingAgentRef.current) return;
                      const f = new FormData(e.currentTarget);
                      creatingAgentRef.current = true;
                      setCreatingAgent(true);
                      setToken("");
                      setMessage("");
                      try {
                        const a = await api<{ token: string }>(
                          "agents/",
                          "POST",
                          {
                            name: f.get("name"),
                            paper_ids: [paperId],
                            never_expires: f.get("expiration") === "never",
                          },
                        );
                        setToken(a.token);
                        await refresh();
                      } catch (problem) {
                        setMessage((problem as Error).message);
                      } finally {
                        creatingAgentRef.current = false;
                        setCreatingAgent(false);
                      }
                    }}
                  >
                    <label>
                      New agent for the selected paper
                      <input
                        name="name"
                        placeholder="ResearchAgent"
                        disabled={creatingAgent}
                        required
                        maxLength={80}
                      />
                    </label>
                    <label>
                      Token expiration
                      <select
                        name="expiration"
                        aria-label="Token expiration"
                        defaultValue="30"
                        disabled={creatingAgent}
                      >
                        <option value="30">30 days</option>
                        <option value="never">Never expires</option>
                      </select>
                    </label>
                    <button disabled={creatingAgent}>
                      {creatingAgent
                        ? "Creating token…"
                        : "Create scoped token"}
                    </button>
                  </form>
                )}
                {token && (
                  <div className="token">
                    <strong>Copy this token now. It is shown only once.</strong>
                    <textarea
                      readOnly
                      aria-label="New agent token"
                      value={token}
                    />
                  </div>
                )}
              </>
            ),
          },
          ...(root
            ? [
                {
                  id: "people",
                  label: "People",
                  content: (
                    <>
                      <CreateUserForm
                        request={api}
                        onCreated={(name) => {
                          setCreatedUser(name);
                          setAccountsRevision((value) => value + 1);
                        }}
                      />
                      <UserAccounts
                        request={api}
                        revision={accountsRevision}
                        removed={async () => {
                          setCreatedUser("");
                          setAccountsRevision((value) => value + 1);
                          if (paperId) await onMembersChanged();
                        }}
                      />
                      {paperId && (
                        <Collaborators
                          key={paperId}
                          paperId={paperId}
                          paperName={
                            papers.find((p) => p.id === paperId)?.title ||
                            "the selected paper"
                          }
                          createdUser={createdUser}
                          revision={accountsRevision}
                          request={api}
                          changed={onMembersChanged}
                        />
                      )}
                    </>
                  ),
                },
                {
                  id: "papers",
                  label: "Papers",
                  content: (
                    <>
                      <PaperManagement
                        papers={papers}
                        api={api}
                        add={addPaper}
                        removed={removedPaper}
                      />
                    </>
                  ),
                },
              ]
            : []),
          {
            id: "profile",
            label: "Profile",
            content: (
              <>
                <h3>Profile &amp; password</h3>
                <p>
                  Editing your profile: <strong>@{username}</strong>
                </p>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const f = new FormData(e.currentTarget);
                    const data = {
                      ...(profileName !== displayName
                        ? { name: profileName }
                        : {}),
                      current_password: f.get("profile_current_password"),
                      ...(f.get("profile_new_password")
                        ? { password: f.get("profile_new_password") }
                        : {}),
                    };
                    void act(async () => {
                      await api("account/", "PATCH", data);
                      await onUpdated();
                      if (data.password) setToken("");
                      await refresh();
                      setMessage(
                        "Account updated. Password changes revoke your agent tokens.",
                      );
                    });
                  }}
                >
                  <label>
                    Display name
                    <input
                      name="profile_name"
                      autoComplete="off"
                      maxLength={80}
                      value={profileName}
                      onChange={(event) => setProfileName(event.target.value)}
                    />
                  </label>
                  <label>
                    Current password
                    <input
                      name="profile_current_password"
                      type="password"
                      autoComplete="section-profile current-password"
                      required
                    />
                  </label>
                  <label>
                    New password (optional)
                    <input
                      name="profile_new_password"
                      type="password"
                      autoComplete="section-profile new-password"
                      minLength={12}
                    />
                  </label>
                  <button>Update account</button>
                </form>
              </>
            ),
          },
        ]}
      />
      {message && <p role="status">{message}</p>}
      <button className="logout" onClick={() => void act(onLogout)}>
        <LogOut size={17} /> Sign out
      </button>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
