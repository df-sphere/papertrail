import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";
import {
  Bot,
  X,
  Plus,
  Copy,
  ArrowUp,
  ChevronLeft,
  ChevronDown,
  ChevronUp,
  Archive,
  Paperclip,
  Pause,
  Play,
  Check,
  Square,
} from "lucide-react";
import {
  getChatDraft,
  getChatProposal,
  mergeMessages,
  statusLabel,
  subscribeChatDraft,
  type Request,
} from "./chatState";
import "./chat.css";
import { isAtChatBottom } from "./chatScroll";

type Service = {
  id: string;
  agent_name: string;
  provider: string;
  label: string;
  machine: string;
  status: string;
  paused: boolean;
  error: string;
  last_seen: string;
  working_directory: string;
  can_commit_without_review?: boolean;
};
type Job = {
  id: string;
  kind: string;
  status: string;
  detail: string;
  body: string;
  proposal_id: string | null;
  context: { branch?: string; draft_id?: string };
};
type Conversation = {
  id: string;
  title: string;
  branch: string;
  session_id: string;
  service_id: string;
  archived: boolean;
  paused: boolean;
  client_state: {
    composer?: string;
    scroll?: number;
    read_id?: number;
    selected_at?: number;
    review_first?: boolean;
    recent_drafts_collapsed?: boolean;
  };
  last_message_id: number;
  job: Job | null;
};
type Approval = {
  id: string;
  job_id: string;
  kind: string;
  payload: Record<string, unknown>;
  status: string;
};
type Detail = Conversation & {
  service: Service;
  approvals: Approval[];
  jobs: Job[];
  recent_drafts?: {
    id: string;
    title: string;
    branch: string;
    status: string;
    last_requested_at: string;
  }[];
};
type Message = {
  id: number;
  role: string;
  body: string;
  created_at: string;
  metadata?: {
    context?: {
      branch?: string;
      draft_id?: string;
      attachments?: { name: string }[];
    };
  };
};
type Attachment = { name: string; text: string };

function CopyId({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false),
    [error, setError] = useState("");
  return (
    <div className="chat-copy">
      <span>{label}</span>
      <code title={value}>{value || "Creating…"}</code>
      <button
        type="button"
        className="icon"
        aria-label={`Copy ${label}`}
        disabled={!value}
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            setCopied(true);
            setTimeout(() => setCopied(false), 1800);
          } catch {
            setError("Select and copy the ID manually.");
          }
        }}
      >
        {copied ? <Check size={14} /> : <Copy size={14} />}
      </button>
      {error && <small>{error}</small>}
    </div>
  );
}

function InputApproval({
  approval,
  decide,
  busy,
}: {
  approval: Approval;
  busy: boolean;
  decide: (
    id: string,
    decision: string,
    answer?: Record<string, string>,
  ) => void;
}) {
  const questions = Array.isArray(approval.payload.questions)
    ? (approval.payload.questions as {
        id: string;
        question: string;
        options?: { label: string; description?: string }[];
      }[])
    : [];
  const [answers, setAnswers] = useState<Record<string, string>>({});
  return (
    <form
      className="chat-approval"
      onSubmit={(e) => {
        e.preventDefault();
        decide(approval.id, "answer", answers);
      }}
    >
      <strong>The agent needs your answer</strong>
      {questions.map((q) => (
        <label key={q.id}>
          {q.question}
          {q.options?.length ? (
            <select
              required
              value={answers[q.id] || ""}
              onChange={(e) =>
                setAnswers({ ...answers, [q.id]: e.target.value })
              }
            >
              <option value="">Choose an answer</option>
              {q.options.map((o) => (
                <option key={o.label}>{o.label}</option>
              ))}
            </select>
          ) : null}
          <input
            required={!q.options?.length}
            value={answers[q.id] || ""}
            placeholder="Your answer"
            onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })}
          />
        </label>
      ))}
      <button className="primary" disabled={busy}>
        {busy ? "Sending answer…" : "Send answer"}
      </button>
    </form>
  );
}

export function Chat({
  paperId,
  branch,
  commit,
  username,
  request,
}: {
  paperId: string;
  branch: string;
  commit: string;
  username: string;
  request: Request;
}) {
  const [open, setOpen] = useState(false),
    [view, setView] = useState<"chats" | "conversation">("chats");
  const [items, setItems] = useState<Conversation[]>([]),
    [services, setServices] = useState<Service[]>([]);
  const [serviceId, setServiceId] = useState(""),
    [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null),
    [messages, setMessages] = useState<Message[]>([]);
  const [composer, setComposer] = useState(""),
    [review, setReview] = useState(true),
    [attachments, setAttachments] = useState<Attachment[]>([]);
  const [archived, setArchived] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [hasOlder, setHasOlder] = useState(false),
    [newMessages, setNewMessages] = useState(false),
    [setup, setSetup] = useState(false);
  const [readingFile, setReadingFile] = useState(false);
  const [stopping, setStopping] = useState<string | null>(null);
  const [recentDraftsCollapsed, setRecentDraftsCollapsed] = useState(false),
    [savingDraftDisplay, setSavingDraftDisplay] = useState(false);
  const draft = useSyncExternalStore(subscribeChatDraft, getChatDraft);
  const proposal = useSyncExternalStore(subscribeChatDraft, getChatProposal);
  const activeProposal = proposal?.paperId === paperId ? proposal : null;
  const [portal, setPortal] = useState<Element>(document.body);
  const activeDraft = draft?.paperId === paperId ? draft : null;
  const scroll = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null);
  const current = useRef({
    selected,
    open,
    archived,
    messages,
    composer,
    review,
  });
  current.current = { selected, open, archived, messages, composer, review };
  const atBottom = useRef(true),
    restored = useRef(false),
    generation = useRef(0),
    requestRef = useRef(request);
  const savedScroll = useRef<number | undefined>(undefined);
  requestRef.current = request;
  const base = `papers/${paperId}/chat/`;
  const pendingCreate = useRef<string | null>(null),
    pendingMessage = useRef<{
      key: string;
      body: unknown;
      text: string;
    } | null>(null);
  const activeConversation = items.find((c) => c.id === selected);
  const badge = items.filter(
    (c) =>
      c.last_message_id > (c.client_state.read_id || 0) ||
      c.job?.status === "waiting_approval" ||
      c.job?.status === "waiting_input",
  ).length;
  async function persist(state: Record<string, unknown>, id = selected) {
    if (id)
      await requestRef.current(base + id + "/", "PATCH", {
        client_state: state,
      });
  }
  async function refresh() {
    const result = await requestRef.current<{
      items: Conversation[];
      services: Service[];
    }>(base + (current.current.archived ? "?archived=1" : ""));
    setItems(result.items);
    setServices(result.services);
    setServiceId(
      (old) =>
        old ||
        result.services.find((s) => s.status === "ready")?.id ||
        result.services[0]?.id ||
        "",
    );
    if (!current.current.selected && result.items.length) {
      const preferred = [...result.items].sort(
        (a, b) =>
          (b.client_state.selected_at || 0) - (a.client_state.selected_at || 0),
      )[0];
      setSelected(preferred.id);
      if (current.current.open) setView("conversation");
    }
  }
  useEffect(() => {
    let live = true,
      running = false;
    const tick = async () => {
      if (running) return;
      running = true;
      try {
        if (live) await refresh();
      } catch (e) {
        if (live) setError((e as Error).message);
      } finally {
        running = false;
      }
    };
    void tick();
    const timer = setInterval(tick, 3000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [paperId, username, archived]);
  useEffect(() => {
    const show = (event: Event) => {
      setOpen(true);
      const id = (event as CustomEvent<{ id?: string }>).detail?.id;
      if (id) {
        setSelected(id);
        setView("conversation");
      } else if (current.current.selected) setView("conversation");
    };
    window.addEventListener("papertrail-open-chat", show);
    return () => window.removeEventListener("papertrail-open-chat", show);
  }, []);
  useEffect(() => {
    document.body.classList.toggle("chat-is-open", open);
    return () => document.body.classList.remove("chat-is-open");
  }, [open]);
  useEffect(() => {
    const update = () =>
      setPortal(
        document.querySelector(".staging-dialog[open] .agent-chat-host") ||
          document.body,
      );
    const observer = new MutationObserver(update);
    observer.observe(document.body, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["open"],
    });
    update();
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!selected) return;
    const epoch = ++generation.current;
    setMessages([]);
    setDetail(null);
    setAttachments([]);
    setBusy(false);
    setSavingDraftDisplay(false);
    restored.current = false;
    savedScroll.current = undefined;
    void requestRef
      .current<Detail>(base + selected + "/")
      .then((value) => {
        if (epoch !== generation.current) return;
        setDetail(value);
        setComposer(value.client_state.composer || "");
        setReview(value.client_state.review_first !== false);
        setRecentDraftsCollapsed(
          value.client_state.recent_drafts_collapsed === true,
        );
        savedScroll.current = value.client_state.scroll;
      })
      .catch((e) => setError(e.message));
    void requestRef
      .current<{ items: Message[]; has_more: boolean }>(
        base + selected + "/messages/",
      )
      .then((value) => {
        if (epoch !== generation.current) return;
        setMessages(value.items);
        setHasOlder(value.has_more);
      })
      .catch((e) => setError(e.message));
    return () => {
      generation.current++;
    };
  }, [selected, paperId]);
  useEffect(() => {
    if (!open || !selected) return;
    let live = true,
      running = false;
    const tick = async () => {
      if (running) return;
      running = true;
      try {
        const [next, additions] = await Promise.all([
          requestRef.current<Detail>(base + selected + "/"),
          requestRef.current<{ items: Message[] }>(
            base +
              selected +
              `/messages/?after=${current.current.messages.at(-1)?.id || 0}`,
          ),
        ]);
        if (!live) return;
        setDetail(next);
        if (additions.items.length) {
          setMessages((old) => mergeMessages(old, additions.items));
          if (!atBottom.current) setNewMessages(true);
        }
      } catch (e) {
        if (live) setError((e as Error).message);
      } finally {
        running = false;
      }
    };
    const timer = setInterval(tick, 2000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [open, selected, paperId]);
  useLayoutEffect(() => {
    if (
      !open ||
      view !== "conversation" ||
      !scroll.current ||
      !detail ||
      !messages.length
    )
      return;
    const element = scroll.current;
    if (!restored.current) {
      element.scrollTop = savedScroll.current ?? element.scrollHeight;
      restored.current = true;
    } else if (atBottom.current) element.scrollTop = element.scrollHeight;
    atBottom.current = isAtChatBottom(element);
  }, [open, view, messages, detail?.id]);
  useEffect(() => {
    if (!detail || detail.id !== selected) return;
    const timer = setTimeout(() => {
      void persist({ composer, review_first: review }).catch(() => {});
    }, 600);
    return () => clearTimeout(timer);
  }, [composer, review, selected, detail?.id]);
  function remember() {
    if (scroll.current) savedScroll.current = scroll.current.scrollTop;
    return persist({
      composer: current.current.composer,
      review_first: current.current.review,
      ...(savedScroll.current !== undefined
        ? { scroll: savedScroll.current }
        : {}),
      ...(atBottom.current
        ? { read_id: current.current.messages.at(-1)?.id || 0 }
        : {}),
    });
  }
  async function choose(id: string) {
    try {
      await remember();
    } catch {
      /* Preserve local text if offline; selection itself remains possible. */
    }
    setSelected(id);
    setView("conversation");
    restored.current = false;
    setError("");
    void persist({ selected_at: Date.now() }, id).catch(() => {});
  }
  async function create() {
    if (!serviceId) return;
    setBusy(true);
    setError("");
    const key = pendingCreate.current || crypto.randomUUID();
    pendingCreate.current = key;
    try {
      await remember();
      const value = await requestRef.current<Conversation>(
        base,
        "POST",
        { service_id: serviceId, branch },
        key,
      );
      pendingCreate.current = null;
      await refresh();
      await choose(value.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function send() {
    if (!composer.trim() || !selected || readingFile) return;
    setBusy(true);
    setError("");
    try {
      let context: Record<string, unknown> = activeProposal
        ? {
            branch: activeProposal.branch,
            base_commit: activeProposal.base,
            proposal_id: activeProposal.id,
          }
        : { branch, base_commit: commit };
      if (activeDraft) {
        const saved = await activeDraft.flush();
        context = {
          branch: saved.branch,
          base_commit: saved.base_commit,
          draft_id: saved.id,
          draft_revision: saved.revision,
          ...(activeDraft.proposalId
            ? { proposal_id: activeDraft.proposalId }
            : {}),
        };
      }
      if (attachments.length) context.attachments = attachments;
      const body = {
        body: composer,
        context,
        review_first:
          !!activeDraft || !detail?.service.can_commit_without_review || review,
      };
      const text = JSON.stringify([selected, composer, attachments]);
      if (!pendingMessage.current || pendingMessage.current.text !== text)
        pendingMessage.current = { key: crypto.randomUUID(), body, text };
      await requestRef.current(
        base + selected + "/messages/",
        "POST",
        pendingMessage.current.body,
        pendingMessage.current.key,
      );
      pendingMessage.current = null;
      setComposer("");
      setAttachments([]);
      await refresh();
      const result = await requestRef.current<{ items: Message[] }>(
        base + selected + `/messages/?after=${messages.at(-1)?.id || 0}`,
      );
      setMessages((old) => mergeMessages(old, result.items));
      if (result.items.length && !atBottom.current) setNewMessages(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function decide(
    id: string,
    decision: string,
    answer?: Record<string, string>,
  ) {
    setBusy(true);
    setError("");
    const epoch = generation.current;
    try {
      await requestRef.current(base + selected + `/approvals/${id}/`, "POST", {
        decision,
        answer,
      });
      const [next, history] = await Promise.all([
        requestRef.current<Detail>(base + selected + "/"),
        requestRef.current<{ items: Message[] }>(
          base +
            selected +
            `/messages/?after=${current.current.messages.at(-1)?.id || 0}`,
        ),
      ]);
      if (epoch !== generation.current) return;
      atBottom.current = true;
      setDetail(next);
      setMessages((old) => mergeMessages(old, history.items));
    } catch (e) {
      if (epoch === generation.current) setError((e as Error).message);
    } finally {
      if (epoch === generation.current) setBusy(false);
    }
  }
  async function toggleRecentDrafts() {
    const value = !recentDraftsCollapsed,
      epoch = generation.current;
    setRecentDraftsCollapsed(value);
    setSavingDraftDisplay(true);
    try {
      await persist({ recent_drafts_collapsed: value });
    } catch (e) {
      if (epoch === generation.current) {
        setRecentDraftsCollapsed(!value);
        setError(
          "Could not save the draft display preference: " +
            (e as Error).message,
        );
      }
    } finally {
      if (epoch === generation.current) setSavingDraftDisplay(false);
    }
  }
  async function update(values: Record<string, unknown>) {
    try {
      setDetail(
        await requestRef.current<Detail>(
          base + selected + "/",
          "PATCH",
          values,
        ),
      );
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function older() {
    if (!scroll.current) return;
    const element = scroll.current,
      height = element.scrollHeight,
      top = element.scrollTop;
    try {
      const value = await requestRef.current<{
        items: Message[];
        has_more: boolean;
      }>(base + selected + `/messages/?before=${messages[0]?.id}`);
      atBottom.current = false;
      setMessages((old) => mergeMessages(old, value.items));
      setHasOlder(value.has_more);
      requestAnimationFrame(() => {
        element.scrollTop = top + element.scrollHeight - height;
      });
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const job = detail?.job;
  const canStop =
    job &&
    ["running", "queued", "waiting_input", "waiting_approval"].includes(
      job.status,
    );
  async function stopRequest() {
    if (!job || !canStop || stopping) return;
    const chatId = selected;
    const version = generation.current;
    setStopping(job.id);
    setError("");
    try {
      await requestRef.current(base + chatId + `/jobs/${job.id}/`, "POST", {
        action: "cancel",
      });
      const updated = await requestRef.current<Detail>(base + chatId + "/");
      if (current.current.selected === chatId && generation.current === version)
        setDetail(updated);
      await refresh();
    } catch (e) {
      if (current.current.selected === chatId && generation.current === version)
        setError((e as Error).message);
    } finally {
      setStopping(null);
    }
  }
  const disconnected = detail?.service.status === "disconnected";
  const displayStatus = detail?.paused
    ? "Paused for local use"
    : disconnected
      ? job?.status === "queued"
        ? "Waiting for service"
        : "Disconnected · latest task status may be unknown"
      : job && ["failed", "interrupted", "cancelled"].includes(job.status)
        ? statusLabel(job.status)
        : !detail?.session_id
          ? "Creating session…"
          : job?.kind === "initialize" && job.status === "completed"
            ? "Ready · waiting for messages"
            : job
              ? statusLabel(job.status)
              : "Ready";
  return createPortal(
    <>
      <button
        className="chat-launcher"
        aria-label="Open private agent chat"
        onClick={() => {
          setOpen(true);
          if (selected) setView("conversation");
        }}
      >
        <Bot size={20} />
        <span>Agent chat</span>
        {badge > 0 && <b>{badge}</b>}
      </button>
      {open && (
        <aside className="agent-chat-panel" aria-label="Private agent chat">
          <header className="chat-header">
            <div>
              <span className="eyebrow">PRIVATE · YOUR AGENTS</span>
              <h2>Agent chat</h2>
            </div>
            <button
              className="icon"
              aria-label="Close agent chat"
              onClick={() => {
                void remember().catch(() => {});
                restored.current = false;
                setOpen(false);
              }}
            >
              <X size={20} />
            </button>
          </header>
          <nav className="chat-navigation">
            <button
              onClick={() => {
                void remember().catch(() => {});
                setView("chats");
              }}
            >
              <ChevronLeft size={15} /> Chats
            </button>
            <select
              aria-label="Agent service for new chat"
              value={serviceId}
              onChange={(e) => {
                setServiceId(e.target.value);
                pendingCreate.current = null;
              }}
            >
              {!services.length && (
                <option value="">No connected services</option>
              )}
              {services.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label} · {s.provider}
                </option>
              ))}
            </select>
            <button disabled={!serviceId || busy} onClick={() => void create()}>
              <Plus size={15} /> New chat
            </button>
          </nav>
          {error && (
            <div className="chat-error" role="alert">
              {error}
              <button
                onClick={() => setError("")}
                aria-label="Dismiss chat error"
              >
                ×
              </button>
            </div>
          )}
          {view === "chats" ? (
            <div className="chat-overview">
              <div className="section-heading">
                <h3>Agent services</h3>
                <button onClick={() => setSetup(!setup)}>
                  {setup ? "Hide setup" : "Connect a service"}
                </button>
              </div>
              {setup && (
                <div className="chat-setup">
                  <p>
                    Create an agent token under Account &amp; agents. On the
                    machine with your data, sign in to Codex or Claude and start
                    the worker with that token.
                  </p>
                  <pre>
                    python paper_platform/agent_worker.py --agent codex
                    --api-url {location.origin} --token-file
                    /path/to/private-token --mcp-python
                    /path/to/mcp-venv/bin/python --cwd /path/to/research
                  </pre>
                  <p>
                    Use <code>--agent claude</code> for Claude. Add{" "}
                    <code>--paper-id {paperId}</code> to create a chat at
                    startup; add <code>--session-id ID</code> to reopen an
                    existing native session.
                  </p>
                </div>
              )}
              {!services.length && (
                <p className="chat-empty">
                  Connect a local worker to make your agent available here. Your
                  existing Codex or Claude login stays on that machine.
                </p>
              )}
              {services.map((s) => (
                <article className="chat-service" key={s.id}>
                  <div>
                    <strong>{s.label}</strong>
                    <span>
                      {s.agent_name} · {s.provider} · {s.machine}
                    </span>
                  </div>
                  <span className={`chat-status status-${s.status}`}>
                    {statusLabel(s.status)}
                  </span>
                  <small>
                    Last contact {new Date(s.last_seen).toLocaleTimeString()}
                    {s.error && ` · ${s.error}`}
                  </small>
                  <button
                    onClick={async () => {
                      try {
                        await requestRef.current(
                          `chat/services/${s.id}/`,
                          "PATCH",
                          { paused: !s.paused },
                        );
                        await refresh();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    {s.paused ? "Resume service" : "Pause new requests"}
                  </button>
                </article>
              ))}
              <div className="section-heading">
                <h3>Your conversations</h3>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={archived}
                    onChange={(e) => setArchived(e.target.checked)}
                  />{" "}
                  Include archived
                </label>
              </div>
              {!items.length && (
                <p className="chat-empty">
                  Start a conversation about this paper. Older chats stay here
                  when you create a new one.
                </p>
              )}
              {items.map((item) => (
                <button
                  className="chat-list-item"
                  key={item.id}
                  onClick={() => void choose(item.id)}
                >
                  <strong>{item.title}</strong>
                  <span>
                    {services.find((s) => s.id === item.service_id)?.label} ·{" "}
                    {item.branch}
                    {item.archived ? " · Archived" : ""}
                  </span>
                  <small>
                    {item.paused
                      ? "Paused"
                      : item.job
                        ? statusLabel(item.job.status)
                        : "Ready"}
                    {item.last_message_id > (item.client_state.read_id || 0)
                      ? " · New messages"
                      : ""}
                  </small>
                </button>
              ))}
            </div>
          ) : !detail ? (
            <p className="chat-empty">Opening conversation…</p>
          ) : (
            <>
              <section className="chat-conversation-info">
                <input
                  aria-label="Conversation title"
                  key={detail.id}
                  defaultValue={detail.title}
                  maxLength={240}
                  onBlur={(e) => {
                    if (
                      e.target.value.trim() &&
                      e.target.value !== detail.title
                    )
                      void update({ title: e.target.value });
                  }}
                />
                <div className="chat-service-line">
                  <strong>
                    {detail.service.agent_name} · {detail.service.provider}
                  </strong>
                  <span
                    className={`chat-status status-${detail.service.status}`}
                  >
                    {statusLabel(detail.service.status)}
                  </span>
                </div>
                <div className="chat-task-controls">
                  <p className="chat-task-status" role="status">
                    {displayStatus}
                    {job &&
                    ["running", "waiting_approval", "waiting_input"].includes(
                      job.status,
                    ) &&
                    !disconnected &&
                    job.detail
                      ? ` · ${job.detail}`
                      : ""}
                  </p>
                  {canStop && (
                    <button
                      type="button"
                      className="chat-stop"
                      disabled={!!stopping}
                      onClick={() => void stopRequest()}
                      aria-label="Stop current request"
                      title="Stop this request. Saved drafts and changes remain available."
                    >
                      <Square size={12} fill="currentColor" />
                      {stopping === job.id ? "Stopping…" : "Stop"}
                    </button>
                  )}
                </div>
                <CopyId label="Chat ID" value={detail.id} />
                <CopyId label="Agent session ID" value={detail.session_id} />
                <div className="chat-small-actions">
                  <button
                    onClick={() => void update({ paused: !detail.paused })}
                  >
                    {detail.paused ? <Play size={13} /> : <Pause size={13} />}{" "}
                    {detail.paused ? "Resume chat" : "Pause new requests"}
                  </button>
                  <button
                    onClick={() => void update({ archived: !detail.archived })}
                  >
                    <Archive size={13} />{" "}
                    {detail.archived ? "Unarchive" : "Archive"}
                  </button>
                </div>
                {detail.paused && (
                  <small>
                    Wait for any running request to finish before opening this
                    session locally.
                  </small>
                )}
              </section>
              <div
                className="chat-messages"
                ref={scroll}
                onScroll={() => {
                  if (scroll.current) {
                    atBottom.current = isAtChatBottom(scroll.current);
                    if (atBottom.current) setNewMessages(false);
                  }
                }}
              >
                {hasOlder && (
                  <button
                    className="chat-load-older"
                    onClick={() => void older()}
                  >
                    Load older messages
                  </button>
                )}
                {!messages.length && (
                  <p className="chat-empty">
                    Ask about your paper, or open an editor to work with your
                    agent on the current draft.
                  </p>
                )}
                {messages.map((message) => (
                  <article
                    className={`chat-message role-${message.role}`}
                    key={message.id}
                  >
                    <div>
                      <strong>
                        {message.role === "user"
                          ? "You"
                          : message.role === "assistant"
                            ? detail.service.agent_name
                            : "Status"}
                      </strong>
                      <time>
                        {new Date(message.created_at).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </time>
                    </div>
                    <p>{message.body}</p>
                    {message.metadata?.context && (
                      <small>
                        {message.metadata.context.draft_id
                          ? "Editor draft"
                          : "Branch " + message.metadata.context.branch}
                        {message.metadata.context.attachments?.map((a) => (
                          <span key={a.name}> · {a.name}</span>
                        ))}
                      </small>
                    )}
                  </article>
                ))}
                {detail.approvals.map((approval) =>
                  approval.kind === "input" ? (
                    <InputApproval
                      key={approval.id}
                      approval={approval}
                      decide={decide}
                      busy={busy}
                    />
                  ) : (
                    <section className="chat-approval" key={approval.id}>
                      <strong>Permission requested</strong>
                      {typeof approval.payload.message === "string" && (
                        <p>{approval.payload.message}</p>
                      )}
                      <details>
                        <summary>Action details</summary>
                        <pre>{JSON.stringify(approval.payload, null, 2)}</pre>
                      </details>
                      <small>
                        Approve this exact action once. Paper publication
                        remains a separate decision.
                      </small>
                      <div>
                        <button
                          className="primary"
                          disabled={busy}
                          onClick={() => void decide(approval.id, "allow")}
                        >
                          Allow once
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => void decide(approval.id, "deny")}
                        >
                          Deny
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => void decide(approval.id, "cancel")}
                        >
                          Cancel task
                        </button>
                      </div>
                    </section>
                  ),
                )}
                {!!detail.recent_drafts?.length && (
                  <section
                    className="chat-recent-drafts"
                    aria-label="Recent drafts"
                  >
                    <button
                      className="chat-recent-drafts-toggle"
                      type="button"
                      aria-label={
                        recentDraftsCollapsed
                          ? "Expand recent drafts"
                          : "Collapse recent drafts"
                      }
                      aria-expanded={!recentDraftsCollapsed}
                      aria-controls={`chat-recent-drafts-${selected}`}
                      disabled={savingDraftDisplay}
                      onClick={() => void toggleRecentDrafts()}
                    >
                      <span>
                        Recent drafts ·{" "}
                        {Math.min(detail.recent_drafts.length, 3)}
                      </span>
                      {recentDraftsCollapsed ? (
                        <ChevronDown size={16} />
                      ) : (
                        <ChevronUp size={16} />
                      )}
                    </button>
                    <div
                      id={`chat-recent-drafts-${selected}`}
                      hidden={recentDraftsCollapsed}
                    >
                      <p>Newest request first · up to three different drafts</p>
                      <ol>
                        {detail.recent_drafts
                          .slice(0, 3)
                          .map((draft, index) => (
                            <li key={draft.id}>
                              <a
                                className="chat-review-link"
                                href={`/?paper=${paperId}&staging=${draft.id}`}
                                target="_blank"
                                rel="noreferrer"
                              >
                                <strong>
                                  {index + 1}
                                  {index === 0 ? " · Latest" : ""} —{" "}
                                  {draft.title} ↗
                                </strong>
                                <small>
                                  {draft.branch} ·{" "}
                                  {draft.status === "published"
                                    ? "Committed"
                                    : draft.status === "ready"
                                      ? "Ready for review"
                                      : draft.status === "closed"
                                        ? "Closed"
                                        : "Draft"}{" "}
                                  ·{" "}
                                  {new Date(
                                    draft.last_requested_at,
                                  ).toLocaleString()}
                                </small>
                              </a>
                            </li>
                          ))}
                      </ol>
                      <p>Find older drafts in Staging.</p>
                    </div>
                  </section>
                )}
                {job && ["failed", "interrupted"].includes(job.status) && (
                  <button
                    onClick={async () => {
                      if (
                        !window.confirm(
                          "Inspect any saved draft, proposal or external job first. Resume this request using the existing session?",
                        )
                      )
                        return;
                      try {
                        await requestRef.current(
                          base + selected + `/jobs/${job.id}/`,
                          "POST",
                          { action: "retry", confirmed: true },
                        );
                        await refresh();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    Resume after inspecting saved work
                  </button>
                )}
              </div>
              {newMessages && (
                <button
                  className="chat-new-messages"
                  onClick={() => {
                    if (scroll.current)
                      scroll.current.scrollTop = scroll.current.scrollHeight;
                    atBottom.current = true;
                    setNewMessages(false);
                    void remember().catch(() => {});
                  }}
                >
                  New messages ↓
                </button>
              )}
              <form
                className="chat-composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  void send();
                }}
              >
                <div className="chat-context">
                  Working on:{" "}
                  <strong>
                    {activeDraft?.label ||
                      (activeProposal
                        ? `Proposal · ${activeProposal.title}`
                        : `Current paper · ${branch}`)}
                  </strong>
                </div>
                <textarea
                  ref={input}
                  aria-label="Message your agent"
                  placeholder={
                    activeDraft
                      ? "Ask the agent to help with this draft…"
                      : "Ask your agent…"
                  }
                  value={composer}
                  maxLength={32000}
                  onChange={(e) => setComposer(e.target.value)}
                  rows={3}
                />
                <div className="chat-composer-actions">
                  <button
                    className="primary"
                    disabled={
                      busy ||
                      readingFile ||
                      !composer.trim() ||
                      detail.paused ||
                      detail.archived ||
                      !commit
                    }
                    aria-label="Send message"
                  >
                    <ArrowUp size={17} />
                  </button>{" "}
                  <label
                    className="checkbox-label"
                    title={
                      activeDraft
                        ? "Edits stay in the open draft until you save or commit them."
                        : !detail.service.can_commit_without_review
                          ? "Enable agent commits under Account & agents → your agent → Permissions."
                          : "Require human approval for this request even though this agent may commit."
                    }
                  >
                    <input
                      type="checkbox"
                      checked={
                        !!activeDraft ||
                        !detail.service.can_commit_without_review ||
                        review
                      }
                      disabled={
                        !!activeDraft ||
                        !detail.service.can_commit_without_review
                      }
                      onChange={(e) => setReview(e.target.checked)}
                    />
                    {activeDraft
                      ? "Keep changes in draft"
                      : !detail.service.can_commit_without_review
                        ? "Human review required"
                        : "Review before committing"}
                  </label>
                  <label
                    className="chat-attach"
                    title="Attach CSV, JSON or text"
                  >
                    <Paperclip size={16} />
                    <span className="sr-only">Attach data or text</span>
                    <input
                      type="file"
                      disabled={readingFile}
                      accept=".csv,.txt,.tex,.json,.py,.md"
                      onChange={async (e) => {
                        const element = e.target,
                          file = element.files?.[0];
                        if (!file) return;
                        if (file.size > 256000 || attachments.length >= 3) {
                          setError(
                            "Attach up to three text files, each at most 256 KB.",
                          );
                          return;
                        }
                        setReadingFile(true);
                        try {
                          const text = await file.text();
                          setAttachments((old) => [
                            ...old,
                            { name: file.name, text },
                          ]);
                          element.value = "";
                        } catch (e) {
                          setError((e as Error).message);
                        } finally {
                          setReadingFile(false);
                        }
                      }}
                    />
                  </label>
                </div>
                {attachments.map((a, i) => (
                  <div className="chat-attachment" key={i}>
                    {a.name}
                    <button
                      type="button"
                      aria-label={`Remove ${a.name}`}
                      onClick={() =>
                        setAttachments(attachments.filter((_, j) => j !== i))
                      }
                    >
                      ×
                    </button>
                  </div>
                ))}
              </form>
            </>
          )}
        </aside>
      )}
    </>,
    portal,
  );
}
