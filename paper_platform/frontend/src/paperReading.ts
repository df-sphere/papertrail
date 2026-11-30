import type { AnchoredThread, Placement } from "./anchors";

export function commentPageGroup(
  thread: Pick<AnchoredThread, "id" | "anchor">,
  placements: Record<string, Placement>,
  page: number,
): "page" | "other_page" | "general" | "unlocated" {
  if (!thread.anchor) return "general";
  const location = placements[thread.id];
  if (!location?.page || !["exact", "relocated"].includes(location.status))
    return "unlocated";
  return location.page === page ? "page" : "other_page";
}

// Pick the page occupying most of the reading viewport; keep the current page
// on a tie, so small movements at page boundaries do not flicker the page count.
export function readingPage(
  pages: { page: number; top: number; bottom: number }[],
  top: number,
  bottom: number,
  current: number,
): number {
  let selected = current,
    best = 0;
  for (const page of pages) {
    const visible = Math.max(
      0,
      Math.min(bottom, page.bottom) - Math.max(top, page.top),
    );
    if (
      visible > best ||
      (visible > 0 && visible === best && page.page === current)
    ) {
      selected = page.page;
      best = visible;
    }
  }
  return selected;
}
