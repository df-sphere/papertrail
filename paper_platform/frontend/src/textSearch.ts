export type TextMatch = { start: number; end: number };

// Literal, case-insensitive search. Keep offsets into the original UTF-16 text
// so selection remains correct even when a Unicode case fold changes length.
export function textMatches(text: string, query: string): TextMatch[] {
  if (!query.trim()) return [];
  const escaped = query.trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(escaped.replace(/\s+/g, "\\s+"), "giu");
  return Array.from(text.matchAll(pattern), (match) => ({
    start: match.index!,
    end: match.index! + match[0].length,
  }));
}

export function textRange(
  root: HTMLElement,
  start: number,
  end: number,
): Range | null {
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  let offset = 0,
    begun = false,
    node: Node | null;
  while ((node = walk.nextNode())) {
    const length = node.textContent?.length || 0;
    if (!begun && start < offset + length) {
      range.setStart(node, Math.max(0, start - offset));
      begun = true;
    }
    if (begun && end <= offset + length) {
      range.setEnd(node, Math.max(0, end - offset));
      return range;
    }
    offset += length;
  }
  return null;
}
