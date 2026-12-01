import * as pdfjs from "pdfjs-dist";
import type { TextContent, TextItem } from "pdfjs-dist/types/src/display/api";
import { normalizeRect } from "./anchors";

const pages = new WeakMap<
  pdfjs.PDFDocumentProxy,
  Map<number, Promise<TextContent>>
>();
export function textPage(doc: pdfjs.PDFDocumentProxy, page: number) {
  if (!pages.has(doc)) pages.set(doc, new Map());
  const cache = pages.get(doc)!;
  if (!cache.has(page))
    cache.set(
      page,
      doc
        .getPage(page)
        .then((p) => p.getTextContent())
        .catch((e) => {
          cache.delete(page);
          throw e;
        }),
    );
  return cache.get(page)!;
}
export function strings(content: TextContent) {
  return content.items
    .filter((item): item is TextItem => "str" in item)
    .map((item) => item.str);
}

export function rangeFor(
  divs: HTMLElement[],
  parts: string[],
  start: number,
  end: number,
) {
  const range = document.createRange();
  let offset = 0,
    begun = false;
  for (let i = 0; i < parts.length; i++) {
    const length = parts[i].length,
      node = divs[i]?.firstChild;
    if (node?.nodeType === Node.TEXT_NODE) {
      if (!begun && start < offset + length) {
        range.setStart(node, Math.max(0, start - offset));
        begun = true;
      }
      if (begun && end <= offset + length) {
        range.setEnd(node, Math.max(0, end - offset));
        return range;
      }
    }
    offset += length + 1;
  }
  return null;
}
export function rectangles(range: Range, surface: HTMLElement) {
  const bounds = surface.getBoundingClientRect(),
    seen = new Set<string>();
  return Array.from(range.getClientRects()).flatMap((value) => {
    const rect = normalizeRect(value, bounds);
    if (
      !rect ||
      rect.width * bounds.width < 0.5 ||
      rect.height * bounds.height < 1
    )
      return [];
    const key = Object.values(rect)
      .map((n) => n.toFixed(5))
      .join();
    if (seen.has(key)) return [];
    seen.add(key);
    return [rect];
  });
}
