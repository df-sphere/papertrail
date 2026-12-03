import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ArrowDown,
  Check,
  CornerUpLeft,
  Paperclip,
  Plus,
  Send,
  Users,
  X,
} from "lucide-react";
import type { Request } from "./AgentPermissions";
import { commentAuthor, type CommentActor, type Recipient } from "./comments";
import { isAtChatBottom, mergeRoomMessages } from "./chatScroll";
import { RemoveRoomMember } from "./RemoveRoomMember";

import {
  PresenceBadge,
  AgentRequests,
  type Presence,
  type AgentRequest,
} from "./AgentActivity";

type AccessRequest = {
  id: string;
  room_id: string;
  room_title: string;
  requester_username: string;
  note: string;
  status: string;
  revision: number;
  can_decide: boolean;
  can_cancel: boolean;
};
type Room = {
  id: string;
  title: string;
  description: string;
  is_member: boolean;
  member_count: number;
  agent_count?: number;
  unread_count: number;
  attention_count: number;
  latest_sequence: number;
  last_read_sequence: number;
  access_request: AccessRequest | null;
};
type Candidate = Recipient & { handle: string; user_id: string };
type Member = {
  id: string;
  username: string;
  name: string;
  presence?: Presence;
  can_remove?: boolean;
};
type RoomAgent = {
  id: string;
  label: string;
  presence: Presence;
  can_remove: boolean;
};
type Members = {
  items: Member[];
  candidates: Member[];
  mentions: Candidate[];
  agents: RoomAgent[];
  agent_candidates: RoomAgent[];
};
type Attachment = {
  id: string;
  name: string;
  media_type: string;
  size: number;
  url: string;
};
type Mention = {
  id: string;
  recipient: Candidate;
  resolved: boolean;
  revision: number;
  can_resolve: boolean;
};
type Message = {
  id: string;
  sequence: number;
  body: string;
  actor: CommentActor;
  agent_requests?: AgentRequest[];
  created_at: string;
  mentions: Mention[];
  attachments: Attachment[];
  tagged: boolean;
  reply_to: {
    id: string;
    body: string;
    actor: CommentActor;
    sequence: number;
  } | null;
};
type Window = {
  room: Room;
  items: Message[];
  has_before: boolean;
  has_after: boolean;
};
export type RoomDestination = {
  roomId: string;
  threadId?: string;
  commentId?: string;
  messageId?: string;
  request: number;
};
const emptyMembers: Members = {
  items: [],
  candidates: [],
  mentions: [],
  agents: [],
  agent_candidates: [],
};

export function General({
  paperId,
  request,
  participants,
  destination,
  changed,
  hideResolved,
  setHideResolved,
  preferenceSaving,
  preferenceError,
  username,
}: {
  paperId: string;
  request: Request;
  participants: Recipient[];
  destination?: RoomDestination;
  changed: () => void;
  hideResolved: boolean;
  setHideResolved: (value: boolean) => void;
  preferenceSaving: boolean;
  preferenceError: string;
  username: string;
}) {
  async function removeMember(target: { user_id?: string; agent_id?: string }) {
    if (gate.current) throw new Error("Wait for the current action to finish.");
    gate.current = true;
    setBusy(true);
    setError("");
    let removed = false;
    try {
      const result = await write<{ is_member: boolean }>(
        prefix + "members/remove/",
        { ...target, confirmed: true },
      );
      removed = true;
      if (!result.is_member) {
        setMessages([]);
        setMembers(emptyMembers);
        setShowMembers(false);
      } else setMembers(await request<Members>(prefix + "members/"));
      setRoom(await request<Room>(prefix));
      changedRef.current();
      await directory();
    } catch (problem) {
      if (!removed) throw problem;
      setError(
        "Member removed, but the member list could not refresh. Reopen Members to refresh it.",
      );
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }
  const base = `papers/${paperId}/rooms/`;
  const [rooms, setRooms] = useState<Room[]>([]),
    [nextOffset, setNextOffset] = useState<number | null>(null);
  const [roomId, setRoomId] = useState(destination?.roomId || ""),
    [room, setRoom] = useState<Room | null>(null);
  const [members, setMembers] = useState<Members>(emptyMembers),
    [accessRequests, setAccessRequests] = useState<AccessRequest[]>([]);
  const [messages, setMessages] = useState<Message[]>([]),
    [older, setOlder] = useState(false),
    [newer, setNewer] = useState(false);
  const [body, setBody] = useState(""),
    [reply, setReply] = useState<Message | null>(null),
    [files, setFiles] = useState<Attachment[]>([]);
  const [unsent, setUnsent] = useState<Attachment[]>([]),
    [showUnsent, setShowUnsent] = useState(false);
  const [error, setError] = useState(""),
    [loading, setLoading] = useState(false),
    [busy, setBusy] = useState(false);
  const [showMembers, setShowMembers] = useState(false),
    [creating, setCreating] = useState(false),
    [focused, setFocused] = useState("");
  const [onlyMentions, setOnlyMentions] = useState(false),
    [newCount, setNewCount] = useState(0);
  const [mention, setMention] = useState<{
      start: number;
      end: number;
      query: string;
    } | null>(null),
    [choice, setChoice] = useState(0);
  const text = useRef<HTMLTextAreaElement>(null),
    stream = useRef<HTMLDivElement>(null),
    follow = useRef(true);
  const gate = useRef(false),
    generation = useRef(0),
    writeKeys = useRef(new Map<string, string>()),
    directoryDepth = useRef(0),
    directoryGeneration = useRef(0);
  const drafts = useRef(
    new Map<
      string,
      { body: string; files: Attachment[]; reply: Message | null }
    >(),
  );
  const visible = useRef<Message[]>([]),
    currentRoom = useRef<Room | null>(null),
    readThrough = useRef(0);
  const changedRef = useRef(changed);
  changedRef.current = changed;
  visible.current = messages;
  currentRoom.current = room;
  const prefix = base + roomId + "/";
  const messageQuery = onlyMentions ? "tagged=1&" : "";
  useLayoutEffect(() => {
    if (follow.current && stream.current)
      stream.current.scrollTop = stream.current.scrollHeight;
  }, [messages]);
  function select(id: string) {
    drafts.current.set(roomId, { body, files, reply });
    const draft = drafts.current.get(id);
    setBody(draft?.body || "");
    setFiles(draft?.files || []);
    setReply(draft?.reply || null);
    setRoomId(id);
    setMention(null);
    setFocused("");
    setShowMembers(false);
    setOnlyMentions(false);
    follow.current = true;
  }
  async function directory(offset = 0) {
    directoryDepth.current = Math.max(directoryDepth.current, offset);
    const version = ++directoryGeneration.current;
    const collected: Room[] = [];
    let cursor: number | null = 0;
    while (cursor !== null && cursor <= directoryDepth.current) {
      const value: { items: Room[]; next_offset: number | null } =
        await request(base + `?offset=${cursor}`);
      collected.push(...value.items);
      cursor = value.next_offset;
    }
    if (version !== directoryGeneration.current) return;
    setRooms(collected);
    setNextOffset(cursor);
  }
  useEffect(() => {
    void directory().catch((e) => setError(e.message));
  }, [base]);
  useEffect(() => {
    if (destination?.roomId) {
      select(destination.roomId);
    }
  }, [destination?.request]);
  async function write<T>(
    path: string,
    data: unknown,
    method = "POST",
  ): Promise<T> {
    const signature = JSON.stringify({ path, data, method });
    let key = writeKeys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      writeKeys.current.set(signature, key);
    }
    const result = await request<T>(path, method, data, key);
    writeKeys.current.delete(signature);
    return result;
  }
  async function act(work: () => Promise<void>) {
    if (gate.current) return;
    gate.current = true;
    setBusy(true);
    setError("");
    try {
      await work();
      changedRef.current();
      await directory();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }
  function focusMessage(id: string) {
    setFocused(id);
    follow.current = false;
    requestAnimationFrame(() => {
      const element = document.getElementById(`chat-message-${id}`);
      if (element) {
        element.scrollIntoView({ block: "center", behavior: "smooth" });
        element.focus({ preventScroll: true });
      }
    });
  }
  async function jump(id: string) {
    if (messages.some((m) => m.id === id)) {
      focusMessage(id);
      return;
    }
    await act(async () => {
      const page = await request<Window>(
        prefix + `messages/?around=${encodeURIComponent(id)}`,
      );
      setMessages(page.items);
      setOlder(page.has_before);
      setNewer(page.has_after);
      focusMessage(id);
    });
  }
  async function markRead() {
    const rows = visible.current,
      r = currentRoom.current;
    if (
      !r?.is_member ||
      onlyMentions ||
      !follow.current ||
      document.visibilityState !== "visible" ||
      !rows.length
    )
      return;
    const seq = rows.at(-1)!.sequence;
    if (seq < r.latest_sequence || seq <= readThrough.current) return;
    readThrough.current = seq;
    try {
      await request(
        prefix + "read/",
        "POST",
        { sequence: seq },
        crypto.randomUUID(),
      );
      setRooms((old) =>
        old.map((x) => (x.id === r.id ? { ...x, unread_count: 0 } : x)),
      );
    } catch {
      readThrough.current = r.last_read_sequence;
    }
  }
  useEffect(() => {
    if (!roomId) return;
    const controller = new AbortController(),
      version = ++generation.current;
    setLoading(true);
    setError("");
    setRoom(null);
    setMessages([]);
    setMembers(emptyMembers);
    setAccessRequests([]);
    setNewCount(0);
    const get = <T,>(path: string) =>
      request<T>(path, "GET", undefined, undefined, {
        signal: controller.signal,
      });
    void (async () => {
      const meta = await get<Room>(prefix);
      if (version !== generation.current) return;
      setRoom(meta);
      currentRoom.current = meta;
      const requests = await get<{ items: AccessRequest[] }>(
        prefix + "access-requests/",
      );
      if (version !== generation.current) return;
      setAccessRequests(requests.items);
      if (!meta.is_member) return;
      let target =
        destination?.roomId === roomId ? destination.messageId : undefined;
      if (!target && destination?.roomId === roomId && destination.threadId) {
        const legacy = await get<{ message_id: string }>(
          prefix +
            `legacy-location/?thread_id=${destination.threadId}&comment_id=${destination.commentId || ""}`,
        );
        target = legacy.message_id;
      }
      const [page, roster, uploads] = await Promise.all([
        get<Window>(
          prefix +
            "messages/?" +
            messageQuery +
            (target ? `around=${target}` : ""),
        ),
        get<Members>(prefix + "members/"),
        get<{ items: Attachment[] }>(prefix + "attachments/"),
      ]);
      if (version !== generation.current) return;
      setMembers(roster);
      setUnsent(uploads.items);
      setMessages(page.items);
      visible.current = page.items;
      setOlder(page.has_before);
      setNewer(page.has_after);
      readThrough.current = meta.last_read_sequence;
      if (target) focusMessage(target);
      else {
        follow.current = true;
        setNewCount(0);
        void markRead();
      }
    })()
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (version === generation.current) setLoading(false);
      });
    return () => {
      controller.abort();
      generation.current++;
    };
  }, [prefix, destination?.request, onlyMentions]);
  useEffect(() => {
    if (!roomId) return;
    let cancelled = false,
      polling = false;
    const timer = setInterval(() => {
      if (polling || gate.current || document.visibilityState !== "visible")
        return;
      polling = true;
      void (async () => {
        const meta = await request<Room>(prefix);
        if (cancelled) return;
        setRoom(meta);
        currentRoom.current = meta;
        const pending = await request<{ items: AccessRequest[] }>(
          prefix + "access-requests/",
        );
        if (cancelled) return;
        setAccessRequests(pending.items);
        if (!meta.is_member) {
          setMessages([]);
          setMembers(emptyMembers);
          await directory();
          return;
        }
        const page = await request<Window>(
          prefix + "messages/?" + messageQuery,
        );
        if (cancelled) return;
        // Keep a historical window intact; new messages wait behind Jump to latest.
        const existing = visible.current,
          last = existing.at(-1)?.sequence || 0;
        const { items: merged, contiguous } = mergeRoomMessages(
          existing,
          page.items,
          onlyMentions,
        );
        if (!contiguous) follow.current = false;
        setMessages(merged);
        visible.current = merged;
        setNewer(!contiguous || page.has_after);
        if (follow.current && contiguous) {
          setNewCount(0);
          void markRead();
        } else setNewCount(Math.max(0, meta.latest_sequence - last));
        const roster = await request<Members>(prefix + "members/");
        if (!cancelled) setMembers(roster);
        if (!cancelled) await directory();
      })()
        .catch((e) => {
          if (!cancelled) {
            setError(e.message);
            if (/not found|membership/i.test(e.message)) {
              setMessages([]);
              setMembers(emptyMembers);
            }
          }
        })
        .finally(() => {
          polling = false;
        });
    }, 5000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [prefix, onlyMentions]);
  async function latest() {
    await act(async () => {
      const page = await request<Window>(prefix + "messages/?" + messageQuery);
      setMessages(page.items);
      visible.current = page.items;
      setOlder(page.has_before);
      setNewer(page.has_after);
      follow.current = true;
      setFocused("");
      setNewCount(0);
      void markRead();
    });
  }
  async function loadOlder() {
    await act(async () => {
      const el = stream.current,
        height = el?.scrollHeight || 0,
        top = el?.scrollTop || 0;
      const page = await request<Window>(
        prefix + `messages/?${messageQuery}before=${messages[0].sequence}`,
      );
      setMessages((old) => [
        ...page.items.filter((m) => !old.some((x) => x.id === m.id)),
        ...old,
      ]);
      setOlder(page.has_before);
      requestAnimationFrame(() => {
        if (el) el.scrollTop = top + el.scrollHeight - height;
      });
    });
  }
  async function send() {
    if (!body.trim() && !files.length) return;
    await act(async () => {
      await write<Message>(prefix + "messages/?" + messageQuery, {
        body,
        reply_to: reply?.id || null,
        attachment_ids: files.map((f) => f.id),
      });
      setBody("");
      setReply(null);
      setFiles([]);
      setMention(null);
      drafts.current.delete(roomId);
      setUnsent((old) => old.filter((f) => !files.some((x) => x.id === f.id)));
      const page = await request<Window>(prefix + "messages/?" + messageQuery);
      const existing = visible.current;
      const last = existing.at(-1)?.sequence || 0;
      const { items, contiguous } = mergeRoomMessages(
        existing,
        page.items,
        onlyMentions,
      );
      if (!contiguous) follow.current = false;
      setMessages(items);
      visible.current = items;
      setRoom(page.room);
      currentRoom.current = page.room;
      if (!existing.length) setOlder(page.has_before);
      setNewer(!contiguous || page.has_after);
      setNewCount(
        follow.current ? 0 : Math.max(0, page.room.latest_sequence - last),
      );
      void markRead();
      text.current?.focus({ preventScroll: true });
    });
  }
  function updateMention(value: string, cursor: number) {
    const match = value
      .slice(0, cursor)
      .match(/(?:^|[^\p{L}\p{N}_@])@([^\s@]*)$/u);
    setMention(
      match
        ? {
            start: cursor - match[1].length - 1,
            end: cursor,
            query: match[1].toLowerCase(),
          }
        : null,
    );
    setChoice(0);
  }
  const candidates = mention
    ? members.mentions
        .filter((p) =>
          (p.handle + " " + p.label).toLowerCase().includes(mention.query),
        )
        .slice(0, 8)
    : [];
  function choose(p: Candidate) {
    if (!mention) return;
    const value =
        body.slice(0, mention.start) +
        "@" +
        p.handle +
        " " +
        body.slice(mention.end),
      cursor = mention.start + p.handle.length + 2;
    setBody(value);
    setMention(null);
    requestAnimationFrame(() => {
      text.current?.focus();
      text.current?.setSelectionRange(cursor, cursor);
    });
  }
  async function upload(selected: FileList | null) {
    if (!selected) return;
    const batch = Array.from(selected);
    if (files.length + batch.length > 5) {
      setError("Attach up to five files per message.");
      return;
    }
    await act(async () => {
      for (const file of batch) {
        if (file.size > 10 * 1024 * 1024)
          throw Error(`${file.name} exceeds 10 MB.`);
        const bytes = new Uint8Array(await file.arrayBuffer());
        let binary = "";
        for (let n = 0; n < bytes.length; n += 32768)
          binary += String.fromCharCode(...bytes.subarray(n, n + 32768));
        const uploaded = await write<Attachment>(prefix + "attachments/", {
          name: file.name,
          content_base64: btoa(binary),
        });
        setFiles((old) =>
          old.some((f) => f.id === uploaded.id) ? old : [...old, uploaded],
        );
        setUnsent((old) => [
          ...old.filter((f) => f.id !== uploaded.id),
          uploaded,
        ]);
      }
    });
  }
  async function decide(row: AccessRequest, action: string) {
    await act(async () => {
      await write(prefix + `access-requests/${row.id}/`, {
        action,
        expected_revision: row.revision,
      });
      setAccessRequests(
        (await request<{ items: AccessRequest[] }>(prefix + "access-requests/"))
          .items,
      );
      const meta = await request<Room>(prefix);
      setRoom(meta);
      if (meta.is_member)
        setMembers(await request<Members>(prefix + "members/"));
    });
  }
  const filtered = messages.filter(
    (m) =>
      (!onlyMentions || m.tagged || m.id === focused) &&
      (!hideResolved ||
        !m.mentions.length ||
        m.mentions.some((t) => !t.resolved) ||
        m.id === focused),
  );
  return (
    <section className="shared-chat" aria-label="Paper Chat">
      <div className="section-heading">
        <div>
          <h2>Chat</h2>
          <p>
            Browse this paper’s rooms. Messages and files are private to room
            members.
          </p>
        </div>
        <button onClick={() => setCreating((v) => !v)}>
          <Plus size={16} />
          New room
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {preferenceError && (
        <p className="error" role="alert">
          {preferenceError}
        </p>
      )}
      {creating && (
        <form
          className="card room-create"
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            void act(async () => {
              const value = await write<Room>(base, {
                title: data.get("title"),
                description: data.get("description"),
                member_ids: data.getAll("members"),
              });
              setCreating(false);
              select(value.id);
            });
          }}
        >
          <label>
            Room name
            <input name="title" required maxLength={120} />
          </label>
          <label>
            What is this room about?
            <textarea name="description" required maxLength={3000} />
          </label>
          <label>
            Add paper collaborators
            <select multiple name="members" aria-label="Initial room members">
              {participants
                .filter((p) => p.kind === "user")
                .map((p) => (
                  <option key={p.id} value={(p.id || "").replace("human:", "")}>
                    {p.label}
                  </option>
                ))}
            </select>
          </label>
          <p className="muted">
            You are added automatically. Any member can add more collaborators
            later.
          </p>
          <button disabled={busy}>Create room</button>
          <button type="button" onClick={() => setCreating(false)}>
            Cancel
          </button>
        </form>
      )}
      <div className="chat-room-layout">
        <aside className="card chat-room-directory" aria-label="Room directory">
          {rooms.map((r) => (
            <button
              key={r.id}
              className={
                "chat-room-entry" + (r.id === roomId ? " selected" : "")
              }
              disabled={busy}
              onClick={() => select(r.id)}
              aria-pressed={r.id === roomId}
            >
              <strong>{r.title}</strong>
              <small>{r.description || "Description not provided yet."}</small>
              <span>
                {r.is_member
                  ? `${r.member_count} members`
                  : r.access_request
                    ? "Access requested"
                    : "Request access"}
                {!!r.unread_count && (
                  <span className="tag">{r.unread_count} unread</span>
                )}
                {!!r.attention_count && (
                  <span className="tag attention">
                    {r.attention_count} mentions
                  </span>
                )}
              </span>
            </button>
          ))}
          {!rooms.length && (
            <p className="empty">Create a room to start chatting.</p>
          )}
          {nextOffset !== null && (
            <button
              onClick={() =>
                void directory(nextOffset).catch((e) => setError(e.message))
              }
            >
              More rooms
            </button>
          )}
        </aside>
        <div className="chat-room-main">
          {loading && <p role="status">Loading room…</p>}
          {!roomId && <p className="empty">Choose a room.</p>}
          {room && (
            <>
              <header className="chat-room-heading">
                <div>
                  <h3>{room.title}</h3>
                  <p>{room.description || "Description not provided yet."}</p>
                </div>
                {room.is_member && (
                  <button
                    aria-expanded={showMembers}
                    onClick={() => setShowMembers((v) => !v)}
                  >
                    <Users size={16} />
                    Members ({room.member_count}{" "}
                    {room.member_count === 1 ? "person" : "people"}
                    {room.agent_count
                      ? `, ${room.agent_count} ${room.agent_count === 1 ? "agent" : "agents"}`
                      : ""}
                    )
                  </button>
                )}
              </header>
              {!room.is_member && (
                <div className="card">
                  <p>Join this room to read its messages and attachments.</p>
                  {room.access_request ? (
                    <p>
                      Your access request is pending. Any room member can
                      approve it.
                    </p>
                  ) : (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const note = new FormData(e.currentTarget).get("note");
                        void act(async () => {
                          await write(prefix + "access-requests/", { note });
                          setRoom(await request<Room>(prefix));
                          setAccessRequests(
                            (
                              await request<{ items: AccessRequest[] }>(
                                prefix + "access-requests/",
                              )
                            ).items,
                          );
                        });
                      }}
                    >
                      <label>
                        Access request note (optional)
                        <textarea name="note" maxLength={1000} />
                      </label>
                      <p className="muted">
                        Your request is visible to all paper collaborators in
                        Pending.
                      </p>
                      <button disabled={busy}>Request access</button>
                    </form>
                  )}
                </div>
              )}
              {showMembers && room.is_member && (
                <section
                  className="card chat-member-panel"
                  aria-label="Room members"
                >
                  <div className="chat-member-heading">
                    <h4>Members</h4>
                    <RemoveRoomMember
                      key={room.id}
                      people={members.items}
                      agents={members.agents || []}
                      username={username}
                      roomTitle={room.title}
                      busy={busy}
                      remove={removeMember}
                    />
                  </div>
                  <ul>
                    {members.items.map((m) => (
                      <li key={m.id}>
                        <span>{m.username}</span>{" "}
                        <PresenceBadge value={m.presence} />
                      </li>
                    ))}
                  </ul>
                  <h4>Agents</h4>
                  <ul>
                    {(members.agents || []).map((a) => (
                      <li key={a.id}>
                        <span>{a.label}</span>{" "}
                        <PresenceBadge value={a.presence} />
                      </li>
                    ))}
                  </ul>
                  {!members.agents?.length && (
                    <p className="muted">
                      No agents have been added to this room.
                    </p>
                  )}
                  {!!members.agent_candidates?.length && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const agent_id = new FormData(e.currentTarget).get(
                          "agent_id",
                        );
                        void act(async () => {
                          setMembers(
                            await write<Members>(prefix + "members/", {
                              agent_id,
                            }),
                          );
                        });
                      }}
                    >
                      <label>
                        Add an agent
                        <select
                          name="agent_id"
                          required
                          aria-label="Add an agent"
                        >
                          {members.agent_candidates.map((a) => (
                            <option key={a.id} value={a.id}>
                              {a.label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button disabled={busy}>Add agent</button>
                    </form>
                  )}
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const user_id = new FormData(e.currentTarget).get(
                        "user_id",
                      );
                      void act(async () => {
                        setMembers(
                          await write<Members>(prefix + "members/", {
                            user_id,
                          }),
                        );
                        setRoom(await request<Room>(prefix));
                        setAccessRequests(
                          (
                            await request<{ items: AccessRequest[] }>(
                              prefix + "access-requests/",
                            )
                          ).items,
                        );
                      });
                    }}
                  >
                    <label>
                      Add a collaborator
                      <select
                        name="user_id"
                        aria-label="Add a collaborator"
                        required
                        defaultValue=""
                      >
                        <option value="" disabled>
                          Select a user
                        </option>
                        {members.candidates.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.username}
                          </option>
                        ))}
                      </select>
                    </label>
                    <button disabled={busy || !members.candidates.length}>
                      Add member
                    </button>
                  </form>
                  <details>
                    <summary>Edit room details</summary>
                    <form
                      key={room.title + room.description}
                      onSubmit={(e) => {
                        e.preventDefault();
                        const data = new FormData(e.currentTarget);
                        void act(async () =>
                          setRoom(
                            await write<Room>(
                              prefix,
                              {
                                title: data.get("title"),
                                description: data.get("description"),
                              },
                              "PATCH",
                            ),
                          ),
                        );
                      }}
                    >
                      <label>
                        Room name
                        <input
                          name="title"
                          defaultValue={room.title}
                          required
                          maxLength={120}
                        />
                      </label>
                      <label>
                        Description
                        <textarea
                          name="description"
                          aria-label="Description"
                          defaultValue={room.description}
                          required
                          maxLength={3000}
                        />
                      </label>
                      <button disabled={busy}>Save room details</button>
                    </form>
                  </details>
                </section>
              )}
              {!!accessRequests.length && (
                <details
                  className="card chat-access-requests"
                  open={!room.is_member}
                >
                  <summary>Access requests ({accessRequests.length})</summary>
                  {accessRequests.map((r) => (
                    <div key={r.id}>
                      <strong>@{r.requester_username}</strong>
                      <p>{r.note || "Would like to join this room."}</p>
                      {r.can_decide && (
                        <>
                          <button
                            disabled={busy}
                            onClick={() => void decide(r, "approve")}
                          >
                            Approve access
                          </button>
                          <button
                            disabled={busy}
                            onClick={() => void decide(r, "decline")}
                          >
                            Decline
                          </button>
                        </>
                      )}
                      {r.can_cancel && (
                        <button
                          disabled={busy}
                          onClick={() => void decide(r, "cancel")}
                        >
                          Cancel request
                        </button>
                      )}
                    </div>
                  ))}
                </details>
              )}
              {room.is_member && (
                <>
                  <div className="chat-stream-tools">
                    <label>
                      <input
                        type="checkbox"
                        checked={onlyMentions}
                        onChange={(e) => setOnlyMentions(e.target.checked)}
                      />
                      Mentions for me
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={hideResolved}
                        disabled={preferenceSaving}
                        onChange={(e) => setHideResolved(e.target.checked)}
                      />
                      Hide resolved requests
                    </label>
                  </div>
                  <div
                    className="chat-message-stream"
                    ref={stream}
                    aria-label="Room messages"
                    onScroll={() => {
                      const el = stream.current;
                      if (el) {
                        follow.current = isAtChatBottom(el);
                        if (follow.current) void markRead();
                      }
                    }}
                  >
                    {older && (
                      <button
                        className="chat-history-button"
                        disabled={busy}
                        onClick={() => void loadOlder()}
                      >
                        Load earlier messages
                      </button>
                    )}
                    {!messages.length && !loading && (
                      <p className="empty">Send the first message.</p>
                    )}
                    {filtered.map((m) => (
                      <article
                        id={`chat-message-${m.id}`}
                        tabIndex={-1}
                        key={m.id}
                        className={
                          "room-message" +
                          (m.actor.owner_username === username ? " own" : "") +
                          (m.id === focused ? " highlighted" : "") +
                          (m.tagged ? " addressed" : "")
                        }
                      >
                        <header>
                          <strong>{commentAuthor(m.actor)}</strong>
                          <PresenceBadge
                            value={
                              m.actor.kind === "agent"
                                ? members.agents?.find(
                                    (a) => a.label === commentAuthor(m.actor),
                                  )?.presence
                                : members.items.find(
                                    (u) =>
                                      u.username ===
                                      (m.actor.username ||
                                        m.actor.owner_username),
                                  )?.presence
                            }
                          />
                          <time dateTime={m.created_at}>
                            {new Date(m.created_at).toLocaleString()}
                          </time>
                        </header>
                        {m.reply_to && (
                          <button
                            className="message-reply-quote"
                            onClick={() => void jump(m.reply_to!.id)}
                          >
                            <CornerUpLeft size={14} />
                            <span>
                              <strong>{commentAuthor(m.reply_to.actor)}</strong>
                              <span>{m.reply_to.body || "Attached file"}</span>
                            </span>
                          </button>
                        )}
                        <div className="room-message-body">{renderBody(m)}</div>
                        <AgentRequests
                          items={m.agent_requests}
                          request={request}
                        />
                        {!!m.attachments.length && (
                          <div className="chat-file-list">
                            {m.attachments.map((f) => (
                              <a key={f.id} className="chat-file" href={f.url}>
                                <Paperclip size={18} />
                                <span>
                                  {f.name}
                                  <small>
                                    {(f.size / 1024).toFixed(0)} KB · Download
                                  </small>
                                </span>
                              </a>
                            ))}
                          </div>
                        )}
                        {!!m.mentions.length && (
                          <div className="message-mentions">
                            {m.mentions.map((tag) => (
                              <span
                                key={tag.id}
                                className={
                                  tag.resolved ? "mention resolved" : "mention"
                                }
                              >
                                @{tag.recipient.label}
                                {tag.resolved ? " · addressed" : ""}
                                {tag.can_resolve && (
                                  <button
                                    disabled={busy}
                                    title={
                                      tag.resolved
                                        ? "Reopen request"
                                        : "Mark addressed"
                                    }
                                    aria-label={`${tag.resolved ? "Reopen request for" : "Mark addressed for"} ${tag.recipient.label}`}
                                    onClick={() =>
                                      void act(async () => {
                                        const updated = await write<Message>(
                                          prefix + `messages/${m.id}/mentions/`,
                                          {
                                            recipient_id: tag.id,
                                            resolved: !tag.resolved,
                                            expected_revision: tag.revision,
                                          },
                                        );
                                        setMessages((old) =>
                                          old.map((x) =>
                                            x.id === m.id ? updated : x,
                                          ),
                                        );
                                      })
                                    }
                                  >
                                    {tag.resolved ? (
                                      "Reopen"
                                    ) : (
                                      <Check size={13} />
                                    )}
                                  </button>
                                )}
                              </span>
                            ))}
                          </div>
                        )}
                        <footer>
                          <button
                            onClick={() => {
                              setReply(m);
                              text.current?.focus();
                            }}
                          >
                            <CornerUpLeft size={14} />
                            Reply
                          </button>
                        </footer>
                      </article>
                    ))}
                    {!filtered.length && !!messages.length && (
                      <p className="empty">No messages match these filters.</p>
                    )}
                  </div>
                  {(newer || newCount > 0) && (
                    <button
                      className="chat-jump-latest"
                      disabled={busy}
                      onClick={() => void latest()}
                    >
                      <ArrowDown size={15} />
                      {newCount ? `${newCount} new messages · ` : ""}Jump to
                      latest
                    </button>
                  )}
                  <form
                    className="chat-room-composer card"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void send();
                    }}
                  >
                    {reply && (
                      <div className="composer-reply">
                        <span>
                          Replying to{" "}
                          <strong>{commentAuthor(reply.actor)}</strong>
                          <small>
                            {reply.body.slice(0, 150) || "Attached file"}
                          </small>
                        </span>
                        <button
                          type="button"
                          aria-label="Cancel reply"
                          onClick={() => setReply(null)}
                        >
                          <X size={16} />
                        </button>
                      </div>
                    )}
                    <label className="sr-only" htmlFor="room-message-input">
                      Message
                    </label>
                    <textarea
                      ref={text}
                      id="room-message-input"
                      placeholder="Message this room… Type @ to mention a member"
                      value={body}
                      maxLength={32000}
                      rows={3}
                      disabled={busy}
                      onChange={(e) => {
                        setBody(e.target.value);
                        updateMention(e.target.value, e.target.selectionStart);
                      }}
                      onClick={(e) =>
                        updateMention(
                          e.currentTarget.value,
                          e.currentTarget.selectionStart,
                        )
                      }
                      onKeyDown={(e) => {
                        if (candidates.length && mention) {
                          if (e.key === "ArrowDown") {
                            e.preventDefault();
                            setChoice((n) => (n + 1) % candidates.length);
                            return;
                          }
                          if (e.key === "ArrowUp") {
                            e.preventDefault();
                            setChoice(
                              (n) =>
                                (n + candidates.length - 1) % candidates.length,
                            );
                            return;
                          }
                          if (e.key === "Enter" || e.key === "Tab") {
                            e.preventDefault();
                            choose(candidates[choice] || candidates[0]);
                            return;
                          }
                          if (e.key === "Escape") {
                            setMention(null);
                            return;
                          }
                        }
                        if (e.key === "Enter" && !e.shiftKey) {
                          e.preventDefault();
                          void send();
                        }
                      }}
                    />
                    {!!candidates.length && (
                      <div
                        className="mention-options"
                        role="listbox"
                        aria-label="Mention a member"
                      >
                        {candidates.map((p, n) => (
                          <button
                            type="button"
                            role="option"
                            aria-selected={n === choice}
                            key={p.id}
                            onMouseDown={(e) => e.preventDefault()}
                            onClick={() => choose(p)}
                          >
                            <strong>{p.label}</strong>
                            <small>@{p.handle}</small>
                          </button>
                        ))}
                      </div>
                    )}
                    {!!files.length && (
                      <div className="chat-file-list">
                        {files.map((f) => (
                          <span key={f.id} className="chat-file">
                            <span>{f.name}</span>
                            <button
                              type="button"
                              aria-label={`Remove ${f.name}`}
                              onClick={() =>
                                setFiles((old) =>
                                  old.filter((x) => x.id !== f.id),
                                )
                              }
                            >
                              <X size={14} />
                            </button>
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="composer-actions">
                      <button
                        disabled={busy || (!body.trim() && !files.length)}
                      >
                        <Send size={16} />
                        {busy ? "Working…" : "Send"}
                      </button>
                      <label className="attach-file">
                        <Paperclip size={16} />
                        Attach
                        <input
                          type="file"
                          multiple
                          accept=".pdf,.png,.jpg,.jpeg,.tex,.txt,.md,.csv"
                          disabled={busy}
                          onChange={(e) => {
                            void upload(e.target.files);
                            e.target.value = "";
                          }}
                        />
                      </label>
                      {!!unsent.filter((f) => !files.some((x) => x.id === f.id))
                        .length && (
                        <button
                          type="button"
                          onClick={() => setShowUnsent((v) => !v)}
                        >
                          Unsent uploads
                        </button>
                      )}
                      <small>
                        Enter to send · Shift+Enter for a new line · 10 MB/file
                      </small>
                    </div>
                    {showUnsent && (
                      <div className="unsent-files">
                        {unsent
                          .filter((f) => !files.some((x) => x.id === f.id))
                          .map((f) => (
                            <div key={f.id}>
                              <span>{f.name}</span>
                              <button
                                type="button"
                                disabled={files.length >= 5}
                                onClick={() => setFiles((old) => [...old, f])}
                              >
                                Attach
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  void act(async () => {
                                    await write(
                                      prefix + `attachments/${f.id}/`,
                                      {},
                                      "DELETE",
                                    );
                                    setUnsent((old) =>
                                      old.filter((x) => x.id !== f.id),
                                    );
                                  })
                                }
                              >
                                Delete upload
                              </button>
                            </div>
                          ))}
                      </div>
                    )}
                  </form>
                </>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function renderBody(message: Message) {
  const handles = message.mentions
    .map((m) => m.recipient.handle)
    .filter(Boolean);
  if (!handles.length) return message.body;
  const escaped = handles.map((h) => h.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const expression = new RegExp(`(@(?:${escaped.join("|")}))(?![\\w./-])`, "g");
  return message.body.split(expression).map((part, i) =>
    handles.includes(part.slice(1)) ? (
      <mark className="inline-mention" key={i}>
        {part}
      </mark>
    ) : (
      part
    ),
  );
}
