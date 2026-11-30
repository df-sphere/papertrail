export type Rect = { x: number; y: number; width: number; height: number };
export type AnchorInput = {
  kind: "text" | "area";
  page: number;
  rects: Rect[];
  quote: string;
  prefix: string;
  suffix: string;
};
export type Anchor = AnchorInput & { commit_id: string; paper_version: string };
export type AnchoredThread = {
  id: string;
  version: string;
  resolved: boolean;
  anchor?: Anchor;
  display_anchor?: Anchor;
};
export type Match = { page: number; start: number; end: number };
export type Placement = {
  status: "exact" | "relocated" | "needs_review" | "checking";
  anchor: Anchor;
  page?: number;
  match?: Match;
};

// Keep a raw UTF-16 offset for every normalized character. This preserves range
// boundaries even when a ligature expands or consecutive spaces collapse.
export function textIndex(raw: string) {
  let text = "";
  const starts: number[] = [],
    ends: number[] = [];
  for (let i = 0; i < raw.length;) {
    const cp = String.fromCodePoint(raw.codePointAt(i)!);
    const end = i + cp.length;
    for (const c of cp.normalize("NFKC")) {
      const value = /\s/u.test(c) ? " " : c;
      if (value === " " && (!text || text.endsWith(" "))) {
        if (text) ends[ends.length - 1] = end;
        continue;
      }
      text += value;
      for (let n = 0; n < value.length; n++) {
        starts.push(i);
        ends.push(end);
      }
    }
    i = end;
  }
  if (text.endsWith(" ")) {
    text = text.slice(0, -1);
    starts.pop();
    ends.pop();
  }
  return { text, starts, ends };
}

export function findPassage(
  pages: { page: number; text: string }[],
  anchor: Pick<AnchorInput, "quote" | "prefix" | "suffix">,
): Match | null {
  const quote = textIndex(anchor.quote).text,
    prefix = textIndex(anchor.prefix).text,
    suffix = textIndex(anchor.suffix).text;
  if (!quote) return null;
  let found: Match | null = null;
  for (const page of pages) {
    const index = textIndex(page.text);
    for (
      let start = index.text.indexOf(quote);
      start !== -1;
      start = index.text.indexOf(quote, start + 1)
    ) {
      const end = start + quote.length;
      if (prefix && !index.text.slice(0, start).trimEnd().endsWith(prefix))
        continue;
      if (suffix && !index.text.slice(end).trimStart().startsWith(suffix))
        continue;
      if (found) return null; // Never choose arbitrarily between repeated passages.
      found = {
        page: page.page,
        start: index.starts[start],
        end: index.ends[end - 1],
      };
    }
  }
  return found;
}

export function rectBetween(
  a: { x: number; y: number },
  b: { x: number; y: number },
): Rect {
  const x = Math.max(0, Math.min(1, Math.min(a.x, b.x))),
    y = Math.max(0, Math.min(1, Math.min(a.y, b.y)));
  return {
    x,
    y,
    width: Math.min(1 - x, Math.abs(b.x - a.x)),
    height: Math.min(1 - y, Math.abs(b.y - a.y)),
  };
}

export function normalizeRect(
  rect: { left: number; top: number; width: number; height: number },
  page: { left: number; top: number; width: number; height: number },
): Rect | null {
  if (page.width <= 0 || page.height <= 0) return null;
  const x = Math.max(0, (rect.left - page.left) / page.width),
    y = Math.max(0, (rect.top - page.top) / page.height);
  const right = Math.min(1, (rect.left + rect.width - page.left) / page.width),
    bottom = Math.min(1, (rect.top + rect.height - page.top) / page.height);
  if (right <= x || bottom <= y) return null;
  return { x, y, width: right - x, height: bottom - y };
}

export function percentRect(rect: Rect) {
  return {
    left: rect.x * 100 + "%",
    top: rect.y * 100 + "%",
    width: rect.width * 100 + "%",
    height: rect.height * 100 + "%",
  };
}
