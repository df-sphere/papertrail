export type SourcePage = { line: number; page: number };
export type PdfNavigation = { page: number; request: number; exact?: boolean };
export type DraftPreview = { pdf: Blob; sourceMap: SourcePage[] };

export function sourceLine(text: string, offset: number): number {
  return text.slice(0, Math.max(0, Math.min(text.length, offset))).split("\n")
    .length;
}

export function pageForLine(
  mapping: SourcePage[],
  line: number,
): number | null {
  if (line === 0) return 1; // The separate manuscript title field.
  let nearest: SourcePage | undefined;
  for (const point of mapping) {
    if (
      !Number.isInteger(point.line) ||
      point.line < 1 ||
      !Number.isInteger(point.page) ||
      point.page < 1
    )
      continue;
    if (
      !nearest ||
      Math.abs(point.line - line) < Math.abs(nearest.line - line) ||
      (Math.abs(point.line - line) === Math.abs(nearest.line - line) &&
        point.line < nearest.line)
    )
      nearest = point;
  }
  return nearest?.page ?? null;
}
