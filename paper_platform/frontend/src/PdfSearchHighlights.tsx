import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import * as pdfjs from "pdfjs-dist";
import { textPage, rangeFor, rectangles } from "./pdfText";
import { percentRect, type Rect } from "./anchors";
import type { TextMatch } from "./textSearch";

export type PdfMatch = TextMatch & { page: number; id: number };
export type PdfSearchState = {
  matches: PdfMatch[];
  active: number;
  request: number;
};

export function PdfSearchHighlights({
  doc,
  page,
  surface,
  root,
  search,
  followed,
}: {
  doc: pdfjs.PDFDocumentProxy;
  page: number;
  surface: RefObject<HTMLDivElement | null>;
  root: RefObject<HTMLDivElement | null>;
  search: PdfSearchState;
  // Lives on PdfPage so scrolling away and lazy-remounting cannot follow twice.
  followed: RefObject<number>;
}) {
  const layer = useRef<HTMLDivElement>(null),
    taskRef = useRef<pdfjs.TextLayer | null>(null);
  const [base, setBase] = useState({ width: 1, height: 1 }),
    [scale, setScale] = useState(1),
    [ready, setReady] = useState(0);
  const [marks, setMarks] = useState<{ id: number; rect: Rect }[]>([]);
  useEffect(() => {
    let live = true,
      task: pdfjs.TextLayer | undefined;
    setMarks([]);
    setReady(0);
    taskRef.current = null;
    layer.current?.replaceChildren();
    void Promise.all([doc.getPage(page), textPage(doc, page)])
      .then(async ([pdf, content]) => {
        if (!live || !layer.current) return;
        const viewport = pdf.getViewport({ scale: 1 });
        setBase({ width: viewport.width, height: viewport.height });
        layer.current.style.setProperty(
          "--total-scale-factor",
          String(viewport.scale * viewport.userUnit),
        );
        task = new pdfjs.TextLayer({
          textContentSource: content,
          container: layer.current,
          viewport,
        });
        await task.render();
        if (live) {
          taskRef.current = task;
          setReady((n) => n + 1);
        }
      })
      .catch(() => {
        /* A failed text layer leaves page navigation available. */
      });
    return () => {
      live = false;
      task?.cancel();
    };
  }, [doc, page]);
  useLayoutEffect(() => {
    if (!surface.current) return;
    const update = () =>
      setScale(surface.current!.getBoundingClientRect().width / base.width);
    const observer = new ResizeObserver(update);
    observer.observe(surface.current);
    update();
    return () => observer.disconnect();
  }, [base.width, surface]);
  useLayoutEffect(() => {
    const task = taskRef.current,
      element = surface.current;
    if (!task || !element) return;
    setMarks(
      search.matches
        .filter((m) => m.page === page)
        .flatMap((match) => {
          const range = rangeFor(
            task.textDivs,
            task.textContentItemsStr,
            match.start,
            match.end,
          );
          return range
            ? rectangles(range, element).map((rect) => ({ id: match.id, rect }))
            : [];
        }),
    );
  }, [search.matches, page, ready, scale]);
  useLayoutEffect(() => {
    if (
      !marks.some((m) => m.id === search.active) ||
      followed.current === search.request
    )
      return;
    const container = root.current;
    const mark = surface.current?.querySelector<HTMLElement>(
      ".pdf-search-highlight.current",
    );
    if (!container || !mark) return;
    // Scroll the PDF pane only. scrollIntoView would also move the source editor.
    const frame = requestAnimationFrame(() => {
      followed.current = search.request;
      const box = container.getBoundingClientRect(),
        hit = mark.getBoundingClientRect();
      container.scrollTop += hit.top - box.top - container.clientHeight / 2;
      container.scrollLeft += hit.left - box.left - container.clientWidth / 2;
    });
    return () => cancelAnimationFrame(frame);
  }, [marks, search.active, search.request]);
  return (
    <div className="pdf-search-highlights" aria-hidden="true">
      <div
        className="pdf-text-scale"
        style={{
          width: base.width,
          height: base.height,
          transform: `scale(${scale})`,
        }}
      >
        <div ref={layer} className="paper-text-layer" />
      </div>
      {marks.map(({ id, rect }, i) => (
        <span
          key={`${id}-${i}`}
          data-search-match={id}
          className={
            "pdf-search-highlight" + (id === search.active ? " current" : "")
          }
          style={percentRect(rect)}
        />
      ))}
    </div>
  );
}
