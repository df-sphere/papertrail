import type { Recipient } from "./comments";

export type RequestTags = {
  tagged: boolean;
  tagged_user: boolean;
  tagged_agents: Recipient[];
  tagged_comment_ids: string[];
};

export function requestLabels(
  tags: Partial<RequestTags>,
  subject = "you",
): string[] {
  if (!tags.tagged) return [];
  const labels = tags.tagged_user ? [`Tagged ${subject}`] : [];
  for (const agent of tags.tagged_agents || [])
    labels.push(
      `Tagged ${subject === "you" ? "your" : `${subject}’s`} agent: ${agent.name || agent.label}`,
    );
  return labels;
}

export type ViewWrite = {
  expanded: boolean;
  sequence: number;
  pending: boolean;
};

export function addressedComments<T extends { id: string }>(conversation: {
  resolved: boolean;
  comments: T[];
  tagged_comment_ids: string[];
}): T[] {
  if (conversation.resolved) return [];
  const ids = new Set(conversation.tagged_comment_ids);
  return conversation.comments.filter((comment) => ids.has(comment.id));
}

// Retain the newest personal choice if a poll began before its write completed.
// Other conversation fields always come from the latest server response.
export function mergeRoomViews<T extends { id: string; expanded: boolean }>(
  threads: T[],
  writes: Map<string, ViewWrite>,
  readSequence: number,
): T[] {
  return threads.map((thread) => {
    const write = writes.get(thread.id);
    return write && (write.pending || write.sequence > readSequence)
      ? { ...thread, expanded: write.expanded }
      : thread;
  });
}
