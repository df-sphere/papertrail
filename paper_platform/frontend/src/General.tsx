import { useEffect, useRef, useState } from "react";
import { Plus, RefreshCw, MessageSquare } from "lucide-react";
import type { Request } from "./AgentPermissions";
import {
  commentAuthor,
  recipientCommand,
  recipientLabel,
  type CommentActor,
  type Recipient,
} from "./comments";
import { stagingRead, stagingRequest } from "./stagingRequests";

type Room = {
  id: string;
  title: string;
  actor: CommentActor;
  thread_count: number;
};
type Comment = {
  id: string;
  body: string;
  actor: CommentActor;
  recipient: Recipient;
  created_at: string;
};
type Thread = {
  id: string;
  room_id: string;
  revision: number;
  resolved: boolean;
  comments: Comment[];
  created_at: string;
};
type RoomList = { items: Room[]; next_cursor: string | null };
type ConversationList = {
  room: Room;
  items: Thread[];
  next_cursor: string | null;
};
export type RoomDestination = {
  roomId: string;
  threadId?: string;
  request: number;
};

export function General({
  paperId,
  request,
  participants,
  destination,
  changed,
}: {
  paperId: string;
  request: Request;
  participants: Recipient[];
  destination?: RoomDestination;
  changed: () => void;
}) {
  const [rooms, setRooms] = useState<RoomList>({
      items: [],
      next_cursor: null,
    }),
    [roomId, setRoomId] = useState(destination?.roomId || "");
  const [room, setRoom] = useState<Room | null>(null),
    [threads, setThreads] = useState<Thread[]>([]),
    [cursor, setCursor] = useState<string | null>(null);
  const [title, setTitle] = useState(""),
    [body, setBody] = useState(""),
    [recipient, setRecipient] = useState("general");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [loading, setLoading] = useState(false),
    [revision, setRevision] = useState(0),
    [roomsRevision, setRoomsRevision] = useState(0);
  const gate = useRef(false),
    retry = useRef<{ signature: string; key: string } | null>(null),
    generation = useRef(0);
  const base = `papers/${paperId}/rooms/`;
  useEffect(() => {
    if (destination?.roomId) {
      setRoomId(destination.roomId);
      setRevision((v) => v + 1);
    }
  }, [destination?.request]);
  useEffect(() => {
    const controller = new AbortController();
    void stagingRead(
      (signal) =>
        request<RoomList>(base, "GET", undefined, undefined, { signal }),
      { signal: controller.signal, label: "rooms" },
    )
      .then((value) => {
        if (controller.signal.aborted) return;
        setRooms(value);
        setRoomId((current) => current || value.items[0]?.id || "");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [base, roomsRevision]);
  useEffect(() => {
    setRoom(null);
    setThreads([]);
    setCursor(null);
    setError("");
    setBody("");
    setRecipient("general");
  }, [roomId]);
  useEffect(() => {
    const current = ++generation.current,
      controller = new AbortController();
    if (!roomId) return;
    setLoading(true);
    void stagingRead(
      async (signal) => {
        const value = await request<ConversationList>(
          base + roomId + "/threads/",
          "GET",
          undefined,
          undefined,
          { signal },
        );
        if (
          destination?.roomId === roomId &&
          destination.threadId &&
          !value.items.some((t) => t.id === destination.threadId)
        ) {
          value.items.push(
            await request<Thread>(
              base + roomId + "/threads/" + destination.threadId + "/",
              "GET",
              undefined,
              undefined,
              { signal },
            ),
          );
        }
        return value;
      },
      { signal: controller.signal, label: "room conversations" },
    )
      .then((value) => {
        if (controller.signal.aborted || current !== generation.current) return;
        setRoom(value.room);
        setThreads(value.items);
        setCursor(value.next_cursor);
        if (destination?.roomId === roomId && destination.threadId)
          requestAnimationFrame(() =>
            document
              .getElementById("room-thread-" + destination.threadId)
              ?.scrollIntoView({ block: "nearest" }),
          );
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
  }, [base, roomId, revision]);
  // Poll only the current first page; explicit refresh handles older loaded pages.
  useEffect(() => {
    if (busy || threads.length > 50) return;
    const timer = setInterval(() => setRevision((v) => v + 1), 15000);
    return () => clearInterval(timer);
  }, [busy, threads.length]);
  async function write<T>(
    path: string,
    value: unknown,
    accepted: (result: T) => void,
  ) {
    if (gate.current) return;
    gate.current = true;
    setBusy(true);
    setError("");
    const signature = JSON.stringify({ path, value });
    if (retry.current?.signature !== signature)
      retry.current = { signature, key: crypto.randomUUID() };
    try {
      const result = await stagingRequest((signal) =>
        request<T>(path, "POST", value, retry.current!.key, { signal }),
      );
      retry.current = null;
      accepted(result);
      changed();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="general-rooms" aria-label="General rooms">
      <div className="section-heading">
        <div>
          <h2>General</h2>
          <p>
            Shared conversation rooms for this paper. Every paper participant
            can create a room, read messages and join the discussion.
          </p>
        </div>
        <button
          disabled={busy || loading}
          onClick={() => {
            setError("");
            setRevision((v) => v + 1);
            setRoomsRevision((v) => v + 1);
          }}
        >
          <RefreshCw size={15} />
          Refresh rooms
        </button>
      </div>
      {error && (
        <div className="banner error" role="alert">
          {error}
        </div>
      )}
      <div className="rooms-layout">
        <aside className="card rooms-list" aria-label="Paper rooms">
          <h3>Rooms</h3>
          {rooms.items.map((item) => (
            <button
              key={item.id}
              disabled={busy}
              aria-pressed={roomId === item.id}
              onClick={() => setRoomId(item.id)}
            >
              <MessageSquare size={16} />
              <span>{item.title}</span>
            </button>
          ))}
          {rooms.next_cursor && (
            <button
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  const next = await request<RoomList>(
                    base + "?before=" + rooms.next_cursor,
                  );
                  setRooms({
                    items: [...rooms.items, ...next.items],
                    next_cursor: next.next_cursor,
                  });
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Load more rooms
            </button>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void write<Room>(base, { title }, (value) => {
                setRooms((old) => ({ ...old, items: [...old.items, value] }));
                setTitle("");
                setRoomId(value.id);
              });
            }}
          >
            <label>
              Room title
              <input
                required
                maxLength={120}
                value={title}
                disabled={busy}
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
            <button disabled={busy}>
              <Plus size={15} />
              Create room
            </button>
          </form>
        </aside>
        <div className="room-conversations">
          {loading && !room && <p role="status">Loading room…</p>}
          {!roomId && (
            <div className="card empty">
              Create the first room to start a conversation.
            </div>
          )}
          {room && (
            <>
              <div className="section-heading">
                <div>
                  <h3>{room.title}</h3>
                  <small>
                    Created by {commentAuthor(room.actor)} · Visible to all
                    paper participants
                  </small>
                </div>
              </div>
              <form
                className="card room-compose"
                onSubmit={(e) => {
                  e.preventDefault();
                  try {
                    void write<Thread>(
                      base + room.id + "/threads/",
                      {
                        body,
                        recipient: recipientCommand(recipient, participants),
                      },
                      (value) => {
                        setThreads((old) => [value, ...old]);
                        setBody("");
                        setRecipient("general");
                      },
                    );
                  } catch (e) {
                    setError((e as Error).message);
                  }
                }}
              >
                <label>
                  Start a conversation
                  <textarea
                    required
                    maxLength={10000}
                    value={body}
                    disabled={busy}
                    onChange={(e) => setBody(e.target.value)}
                  />
                </label>
                <RecipientSelect
                  value={recipient}
                  set={setRecipient}
                  participants={participants}
                  disabled={busy}
                  label="Conversation recipient"
                />
                <p>
                  Choose a user or agent to put this conversation in their
                  Pending list. General messages remain shared in this room.
                </p>
                <button className="primary" disabled={busy}>
                  Post message
                </button>
              </form>
              {!threads.length && !loading && (
                <p className="empty">No conversations yet.</p>
              )}
              {threads.map((thread) => (
                <Conversation
                  key={thread.id}
                  thread={thread}
                  participants={participants}
                  busy={busy}
                  focused={destination?.threadId === thread.id}
                  fail={setError}
                  write={(value, accepted) =>
                    void write<Thread>(
                      base + room.id + "/threads/" + thread.id + "/",
                      value,
                      (result) => {
                        setThreads((old) =>
                          old.map((item) =>
                            item.id === result.id ? result : item,
                          ),
                        );
                        accepted();
                      },
                    )
                  }
                />
              ))}
              {cursor && (
                <button
                  disabled={busy}
                  onClick={async () => {
                    const current = generation.current;
                    setBusy(true);
                    try {
                      const next = await request<ConversationList>(
                        base + room.id + "/threads/?before=" + cursor,
                      );
                      if (current === generation.current) {
                        setThreads((old) => [
                          ...old,
                          ...next.items.filter(
                            (item) =>
                              !old.some((previous) => previous.id === item.id),
                          ),
                        ]);
                        setCursor(next.next_cursor);
                      }
                    } catch (e) {
                      setError((e as Error).message);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Older conversations
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function RecipientSelect({
  value,
  set,
  participants,
  disabled,
  label,
}: {
  value: string;
  set: (value: string) => void;
  participants: Recipient[];
  disabled: boolean;
  label: string;
}) {
  return (
    <label>
      To
      <select
        aria-label={label}
        value={value}
        disabled={disabled}
        onChange={(e) => set(e.target.value)}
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
  );
}

function Conversation({
  thread,
  participants,
  busy,
  focused,
  write,
  fail,
}: {
  thread: Thread;
  participants: Recipient[];
  busy: boolean;
  focused: boolean;
  fail: (message: string) => void;
  write: (value: unknown, accepted: () => void) => void;
}) {
  const [expanded, setExpanded] = useState(false),
    [reply, setReply] = useState(false),
    [body, setBody] = useState(""),
    [recipient, setRecipient] = useState("general");
  useEffect(() => {
    if (thread.resolved) {
      setExpanded(false);
      setReply(false);
    }
  }, [thread.resolved]);
  useEffect(() => {
    if (focused) setExpanded(true);
  }, [focused]);
  const visible = !thread.resolved || expanded;
  return (
    <article
      className="card room-thread"
      id={"room-thread-" + thread.id}
      tabIndex={-1}
    >
      <div className="section-heading">
        <span className="tag">
          {thread.resolved ? "Resolved" : "Open conversation"}
        </span>
        {thread.resolved && (
          <button onClick={() => setExpanded((v) => !v)}>
            {expanded ? "Collapse conversation" : "Expand conversation"}
          </button>
        )}
      </div>
      {!visible && <p>{thread.comments[0]?.body.slice(0, 180)}</p>}
      {visible &&
        thread.comments.map((comment) => (
          <div className="room-message" key={comment.id}>
            <strong>
              {commentAuthor(comment.actor)} →{" "}
              {recipientLabel(comment.recipient)}
            </strong>
            <small>{new Date(comment.created_at).toLocaleString()}</small>
            <p className="comment-body">{comment.body}</p>
          </div>
        ))}
      {visible && (
        <div className="inline">
          <button disabled={busy} onClick={() => setReply((v) => !v)}>
            {reply ? "Cancel reply" : "Reply"}
          </button>
          <button
            disabled={busy}
            onClick={() =>
              write(
                {
                  action: "resolve",
                  resolved: !thread.resolved,
                  expected_revision: thread.revision,
                },
                () => {},
              )
            }
          >
            {thread.resolved ? "Reopen" : "Resolve"}
          </button>
        </div>
      )}
      {reply && visible && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            try {
              write(
                {
                  action: "reply",
                  body,
                  recipient: recipientCommand(recipient, participants),
                },
                () => {
                  setBody("");
                  setReply(false);
                  setRecipient("general");
                },
              );
            } catch (e) {
              fail((e as Error).message);
            }
          }}
        >
          <label>
            Your reply
            <textarea
              required
              maxLength={10000}
              value={body}
              disabled={busy}
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
          <RecipientSelect
            value={recipient}
            set={setRecipient}
            participants={participants}
            disabled={busy}
            label="Reply recipient"
          />
          <button disabled={busy}>Post reply</button>
        </form>
      )}
    </article>
  );
}
