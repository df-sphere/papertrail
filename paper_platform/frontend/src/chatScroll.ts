type ScrollPosition = {
  scrollHeight: number;
  scrollTop: number;
  clientHeight: number;
};

export function isAtChatBottom(element: ScrollPosition) {
  // Allow rounding without treating a deliberate scroll up as following the chat.
  return element.scrollHeight - element.scrollTop - element.clientHeight <= 8;
}

export function mergeRoomMessages<T extends { id: string; sequence: number }>(
  existing: T[],
  incoming: T[],
  filtered = false,
) {
  const last = existing.at(-1)?.sequence || 0;
  const contiguous =
    filtered ||
    !existing.length ||
    !incoming.length ||
    incoming[0].sequence <= last + 1;
  const updates = new Map(incoming.map((message) => [message.id, message]));
  const items = new Map(
    existing.map((message) => [message.id, updates.get(message.id) || message]),
  );
  // Keep old reading windows intact when the latest page has skipped messages.
  // Jump to latest explicitly opens that separate window.
  if (contiguous)
    for (const message of incoming) items.set(message.id, message);
  return {
    items: [...items.values()].sort((a, b) => a.sequence - b.sequence),
    contiguous,
  };
}
