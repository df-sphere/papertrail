import { useEffect, useState } from "react";
import type { Request } from "./AgentPermissions";
import {
  commentAuthor,
  recipientLabel,
  type CommentActor,
  type Recipient,
} from "./comments";
import { addressedComments } from "./conversationRequests";
import { stagingRead } from "./stagingRequests";

type Conversation = {
  id: string;
  resolved: boolean;
  tagged_comment_ids: string[];
  comments: {
    id: string;
    body: string;
    actor: CommentActor;
    recipient: Recipient;
  }[];
};
type RequestList = { items: Conversation[]; next_cursor: string | null };

export function RoomRequests({
  paperId,
  roomId,
  title,
  request,
  revision,
  select,
  close,
}: {
  paperId: string;
  roomId: string;
  title: string;
  request: Request;
  revision: number;
  select: (threadId: string, commentId: string) => void;
  close: () => void;
}) {
  const [data, setData] = useState<RequestList>({
    items: [],
    next_cursor: null,
  });
  const [pages, setPages] = useState(1),
    [loading, setLoading] = useState(true);
  const [error, setError] = useState(""),
    [retry, setRetry] = useState(0);
  const base = `papers/${paperId}/rooms/${roomId}/threads/?tagged=1`;
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    void stagingRead(
      async (signal) => {
        const value = await request<RequestList>(
          base,
          "GET",
          undefined,
          undefined,
          { signal },
        );
        for (let n = 1; n < pages && value.next_cursor; n++) {
          const next = await request<RequestList>(
            base + "&before=" + value.next_cursor,
            "GET",
            undefined,
            undefined,
            { signal },
          );
          value.items.push(
            ...next.items.filter(
              (item) => !value.items.some((old) => old.id === item.id),
            ),
          );
          value.next_cursor = next.next_cursor;
        }
        return value;
      },
      { signal: controller.signal, label: "room requests" },
    )
      .then((value) => {
        if (!controller.signal.aborted) setData(value);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base, pages, revision, retry]);
  const groups = data.items
    .map((thread) => ({ thread, comments: addressedComments(thread) }))
    .filter((group) => group.comments.length);
  return (
    <section
      className="room-request-chooser"
      id={"room-requests-" + roomId}
      aria-label={"Requests for you in " + title}
    >
      <div className="room-request-heading">
        <strong>Choose a request</strong>
        <button type="button" onClick={close} aria-label="Close request list">
          Close
        </button>
      </div>
      <small>Select a comment to expand its conversation and jump to it.</small>
      {loading && <p role="status">Loading requests…</p>}
      {error && (
        <div role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => setRetry((n) => n + 1)}>
            Retry requests
          </button>
        </div>
      )}
      {!loading && !error && !groups.length && (
        <p>No unresolved requests remain in this room.</p>
      )}
      {groups.map(({ thread, comments }) => (
        <article
          className="room-request-group"
          key={thread.id}
          data-thread-id={thread.id}
        >
          <p className="room-request-title">
            {thread.comments[0]?.body.slice(0, 110)}
          </p>
          <small>
            {comments.length} addressed{" "}
            {comments.length === 1 ? "comment" : "comments"}
          </small>
          {comments.map((comment) => (
            <button
              className="room-request-choice"
              type="button"
              key={comment.id}
              onClick={() => select(thread.id, comment.id)}
            >
              <strong>
                {commentAuthor(comment.actor)} →{" "}
                {recipientLabel(comment.recipient)}
              </strong>
              <span>{comment.body.slice(0, 180)}</span>
              <small>Open this comment</small>
            </button>
          ))}
        </article>
      ))}
      {data.next_cursor && (
        <button
          type="button"
          disabled={loading}
          onClick={() => setPages((n) => n + 1)}
        >
          More requests
        </button>
      )}
    </section>
  );
}
