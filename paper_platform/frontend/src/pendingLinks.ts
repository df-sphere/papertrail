export function readPendingLink(
  search: string,
): { paper: string; focus: string } | null {
  const params = new URLSearchParams(search);
  const paper = params.get("pending") || "";
  const focus = params.get("focus") || "";
  if (
    params.getAll("pending").length !== 1 ||
    !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
      paper,
    ) ||
    focus.length > 240
  )
    return null;
  return { paper, focus };
}
export function matchesPendingFocus(
  item: {
    id: string;
    thread_id?: string;
    comment_id?: string;
    message_id?: string;
  },
  focus: string,
) {
  return (
    !!focus &&
    [item.id, item.thread_id, item.comment_id, item.message_id].includes(focus)
  );
}
export function clearPendingLocation(href: string): string {
  const url = new URL(href);
  url.searchParams.delete("pending");
  url.searchParams.delete("focus");
  return url.pathname + url.search + url.hash;
}
