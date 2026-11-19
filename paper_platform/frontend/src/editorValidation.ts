import type { Source } from "./latexSource";

// Compare with the published source, not with text extracted into the editor.
export function hasManuscriptChanges(
  savedTitle: string,
  saved: Source | undefined,
  draft: Source,
): boolean {
  const title = draft.title.trim();
  const body = draft.body.replace(/\r\n?/g, "\n");
  return (
    !saved ||
    savedTitle !== title ||
    saved.title !== title ||
    saved.format !== draft.format ||
    saved.body !== body
  );
}

export function manuscriptProblem(draft: Source): string {
  if (!draft.title.trim()) return "Add a paper title before continuing.";
  if (!draft.body.trim()) return "Add manuscript text before continuing.";
  return "";
}

export function branchProblem(
  creating: boolean,
  name: string,
  existing: string[],
): string {
  if (!creating) return "";
  if (!name) return "Enter a name for the new branch.";
  if (
    !/^[A-Za-z0-9][A-Za-z0-9._/-]{0,79}$/.test(name) ||
    name.split("/").some((part) => ["", ".", ".."].includes(part))
  )
    return "Use a branch name of 1–80 letters, numbers, underscores, dots, dashes or slashes, without empty or relative path segments.";
  if (name.startsWith("review/"))
    return "Choose a branch name outside review/; review branches are managed through merge proposals.";
  if (existing.includes(name))
    return "That branch already exists. Choose another name or save to the existing branch.";
  return "";
}
