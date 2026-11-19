type TextItem = { str: string; transform: number[]; hasEOL: boolean };

export function pageText(items: (TextItem | { type: string })[]): string {
  let lastY: number | null = null;
  const lines: string[] = [];
  for (const item of items) {
    if (!("str" in item)) continue;
    const y = Math.round(item.transform[5]);
    if (lastY !== null && Math.abs(y - lastY) > 3) lines.push("\n");
    lines.push(item.str + (item.hasEOL ? "\n" : " "));
    lastY = item.hasEOL ? null : y;
  }
  return lines
    .join("")
    .replace(/ *\n */g, "\n")
    .trim();
}

// Split only a complete, recognized title near the start of the first page.
// Unmatched text remains intact: PDF metadata alone is not evidence of its title.
export function editablePdfText(
  pages: string[],
  workspaceTitle: string,
  pdfTitle?: unknown,
) {
  const all = pages.join("\n\n").trim();
  if (!all)
    throw Error(
      "This PDF has no selectable text. Paste the manuscript text to edit it.",
    );
  if (all.length > 100000)
    throw Error("The manuscript exceeds the editor's 100,000-character limit.");
  const normalize = (value: string) =>
    value.replace(/\s+/g, " ").trim().toLocaleLowerCase();
  const candidates = [pdfTitle, workspaceTitle].filter(
    (t): t is string => typeof t === "string" && !!t.trim() && t.length <= 240,
  );
  const first = (pages[0] || "").split("\n");
  for (const candidate of candidates) {
    const expected = normalize(candidate);
    for (let start = 0; start < Math.min(first.length, 8); start++) {
      for (
        let end = start + 1;
        end <= Math.min(first.length, start + 4);
        end++
      ) {
        if (normalize(first.slice(start, end).join(" ")) !== expected) continue;
        const title = first
          .slice(start, end)
          .join(" ")
          .replace(/\s+/g, " ")
          .trim();
        first.splice(start, end - start);
        return {
          title,
          body: [first.join("\n").trim(), ...pages.slice(1)]
            .join("\n\n")
            .trim(),
        };
      }
    }
  }
  return { title: workspaceTitle, body: all };
}
