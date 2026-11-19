export type Source = {
  format: "markdown" | "latex";
  title: string;
  body: string;
};

export function escapeLatex(text: string): string {
  const map: Record<string, string> = {
    "\\": "\\textbackslash{}",
    "{": "\\{",
    "}": "\\}",
    "%": "\\%",
    "&": "\\&",
    $: "\\$",
    "#": "\\#",
    _: "\\_",
    "~": "\\textasciitilde{}",
    "^": "\\textasciicircum{}",
  };
  return text.replace(/[\\{}%&$#_~^]/g, (c) => map[c]);
}

export function toLatex(text: string, markdown = false): string {
  // PDF extraction is plain text, never executable TeX. Markdown conversion
  // deliberately handles only the subset supported by the previous editor.
  const converted = text
    .split("\n")
    .map((line) => {
      const heading = markdown && /^(#{1,3})\s+(.+)/.exec(line);
      if (heading)
        return `\\${heading[1].length === 3 ? "subsection" : "section"}{${escapeLatex(heading[2])}}`;
      let escaped = escapeLatex(line);
      if (markdown)
        escaped = escaped
          .replace(/\*\*([^*]+)\*\*/g, "\\textbf{$1}")
          .replace(/\*([^*]+)\*/g, "\\textit{$1}");
      return escaped;
    })
    .join("\n");
  return String.raw`\documentclass{article}
\usepackage{amsmath,amssymb,geometry,graphicx,booktabs,hyperref}
\geometry{margin=1in}
\title{\papertitle}
\author{}
\date{}
\begin{document}
\maketitle

${converted}

\end{document}`;
}

export type DiffLine = { kind: "same" | "removed" | "added"; text: string };
export function sourceDiff(before: Source, after: Source): DiffLine[] {
  const lines = (s: Source) => [
    `Title: ${s.title}`,
    `Format: ${s.format}`,
    "",
    ...s.body.split("\n"),
  ];
  const a = lines(before),
    b = lines(after);
  // Bounded dynamic programming: at most 2004 x 2004 lines (API limit).
  // Oversized imported input uses a truthful full replacement view.
  if (a.length * b.length > 4100000)
    return [
      ...a.map((text) => ({ kind: "removed" as const, text })),
      ...b.map((text) => ({ kind: "added" as const, text })),
    ];
  const width = b.length + 1,
    table = new Uint16Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      table[i * width + j] =
        a[i] === b[j]
          ? table[(i + 1) * width + j + 1] + 1
          : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
  const result: DiffLine[] = [];
  let i = 0,
    j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      result.push({ kind: "same", text: a[i++] });
      j++;
    } else if (
      i < a.length &&
      (j === b.length || table[(i + 1) * width + j] >= table[i * width + j + 1])
    )
      result.push({ kind: "removed", text: a[i++] });
    else result.push({ kind: "added", text: b[j++] });
  }
  return result;
}
