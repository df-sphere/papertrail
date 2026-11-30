import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import * as pdfjs from "pdfjs-dist";
import type { TextContent, TextItem } from "pdfjs-dist/types/src/display/api";
import {
  findPassage,
  normalizeRect,
  percentRect,
  rectBetween,
  type AnchorInput,
  type AnchoredThread,
  type Placement,
  type Rect,
} from "./anchors";

export type AnnotationOptions = {
  context: string;
  threads: AnchoredThread[];
  numbers: Record<string, number>;
  version: string;
  visible: boolean;
  focused?: string;
  focusRequest?: number;
  scrollToPaper: boolean;
  busy: boolean;
  reattaching: boolean;
  select: (anchor: AnchorInput) => void;
  focus: (id: string) => void;
  placements: (values: Record<string, Placement>) => void;
  cancelReattach: () => void;
};
const pages = new WeakMap<
  pdfjs.PDFDocumentProxy,
  Map<number, Promise<TextContent>>
>();
function textPage(doc: pdfjs.PDFDocumentProxy, page: number) {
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
function strings(content: TextContent) {
  return content.items
    .filter((item): item is TextItem => "str" in item)
    .map((item) => item.str);
}

function rangeFor(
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
function rectangles(range: Range, surface: HTMLElement) {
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

export function PdfAnnotations({
  doc,
  page,
  surface,
  controls,
  options,
  navigate,
}: {
  doc: pdfjs.PDFDocumentProxy;
  page: number;
  surface: RefObject<HTMLDivElement | null>;
  controls: RefObject<HTMLDivElement | null>;
  options: AnnotationOptions;
  navigate: (page: number) => void;
}) {
  const layer = useRef<HTMLDivElement>(null),
    rendered = useRef<pdfjs.TextLayer | null>(null),
    latest = useRef(options);
  latest.current = options;
  const [base, setBase] = useState({ width: 1, height: 1 }),
    [scale, setScale] = useState(1),
    [ready, setReady] = useState(0);
  const [selection, setSelection] = useState<AnchorInput | null>(null),
    [areaMode, setAreaMode] = useState(false);
  const [area, setArea] = useState<Rect>({
      x: 0.15,
      y: 0.2,
      width: 0.7,
      height: 0.15,
    }),
    drag = useRef<{ x: number; y: number } | null>(null);
  const [error, setError] = useState(""),
    [placements, setPlacements] = useState<Record<string, Placement>>({});
  const [projected, setProjected] = useState<Record<string, Rect[]>>({});
  const followedFocus = useRef("");
  const signature = JSON.stringify(
    options.threads
      .filter((t) => t.anchor)
      .map((t) => [t.id, t.display_anchor || t.anchor]),
  );
  useEffect(() => {
    setSelection(null);
    setAreaMode(false);
    setError("");
  }, [page]);
  useEffect(() => {
    let active = true;
    const anchors = latest.current.threads
      .filter((t) => t.anchor)
      .map((t) => ({ id: t.id, anchor: (t.display_anchor || t.anchor)! }));
    const values: Record<string, Placement> = {};
    for (const { id, anchor } of anchors)
      values[id] = {
        anchor,
        status:
          anchor.paper_version === options.version
            ? anchor.page <= doc.numPages
              ? "exact"
              : "needs_review"
            : anchor.kind === "text"
              ? "checking"
              : "needs_review",
        ...(anchor.paper_version === options.version &&
        anchor.page <= doc.numPages
          ? { page: anchor.page }
          : {}),
      };
    function publish() {
      if (active) {
        setPlacements({ ...values });
        latest.current.placements({ ...values });
      }
    }
    publish();
    if (!Object.values(values).some((p) => p.status === "checking"))
      return () => {
        active = false;
      };
    void (async () => {
      try {
        const all = [];
        for (let n = 1; n <= doc.numPages; n++) {
          if (!active) return;
          all.push({
            page: n,
            text: strings(await textPage(doc, n)).join(" "),
          });
        }
        for (const value of Object.values(values))
          if (value.status === "checking") {
            const match = findPassage(all, value.anchor);
            Object.assign(
              value,
              match
                ? { status: "relocated", page: match.page, match }
                : { status: "needs_review" },
            );
          }
      } catch {
        for (const value of Object.values(values))
          if (value.status === "checking") value.status = "needs_review";
      }
      publish();
    })();
    return () => {
      active = false;
    };
  }, [doc, options.version, options.context, signature]);
  useEffect(() => {
    const place = options.focused ? placements[options.focused] : undefined;
    const request = [
      options.context,
      options.focused,
      options.focusRequest,
    ].join("|");
    if (place?.page && followedFocus.current !== request) {
      followedFocus.current = request;
      navigate(place.page);
    }
  }, [options.focused, options.focusRequest, placements]);
  useEffect(() => {
    let active = true;
    let task: pdfjs.TextLayer | undefined;
    rendered.current = null;
    setReady(0);
    setProjected({});
    if (layer.current) layer.current.replaceChildren();
    void Promise.all([doc.getPage(page), textPage(doc, page)])
      .then(async ([pdf, content]) => {
        if (!active || !layer.current) return;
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
        if (active) {
          rendered.current = task;
          setReady((v) => v + 1);
        }
      })
      .catch((e) => {
        if (active && e.name !== "AbortException")
          setError(
            "Text selection is unavailable on this page. You can still comment on an area.",
          );
      });
    return () => {
      active = false;
      task?.cancel();
    };
  }, [doc, page]);
  useLayoutEffect(() => {
    if (!surface.current) return;
    const observer = new ResizeObserver(() =>
      setScale(surface.current!.getBoundingClientRect().width / base.width),
    );
    observer.observe(surface.current);
    setScale(surface.current.getBoundingClientRect().width / base.width);
    return () => observer.disconnect();
  }, [base.width, surface]);
  useLayoutEffect(() => {
    const task = rendered.current,
      element = surface.current;
    if (!task || !element) return;
    const result: Record<string, Rect[]> = {};
    for (const [id, value] of Object.entries(placements))
      if (value.page === page) {
        if (value.status === "exact") result[id] = value.anchor.rects;
        else if (value.match) {
          const range = rangeFor(
            task.textDivs,
            task.textContentItemsStr,
            value.match.start,
            value.match.end,
          );
          if (range) result[id] = rectangles(range, element);
        }
      }
    setProjected(result);
  }, [placements, page, ready, scale, surface]);
  useEffect(() => {
    if (
      !options.scrollToPaper ||
      !options.focused ||
      !projected[options.focused]
    )
      return;
    const frame = requestAnimationFrame(() =>
      surface.current
        ?.querySelector<HTMLElement>(`[data-anchor-id="${options.focused}"]`)
        ?.scrollIntoView({ block: "center", inline: "nearest" }),
    );
    return () => cancelAnimationFrame(frame);
  }, [options.focused, options.focusRequest, options.scrollToPaper, projected]);

  function capture(event?: React.MouseEvent) {
    if (areaMode || options.busy) return;
    const chosen = window.getSelection(),
      task = rendered.current,
      element = surface.current;
    if (!chosen || !task || !element || !layer.current) return;
    if (chosen.isCollapsed || !chosen.rangeCount) {
      if (event && options.visible) {
        const box = element.getBoundingClientRect();
        const x = (event.clientX - box.left) / box.width,
          y = (event.clientY - box.top) / box.height;
        const match = Object.entries(projected).find(([, rects]) =>
          rects.some(
            (r) =>
              x >= r.x && x <= r.x + r.width && y >= r.y && y <= r.y + r.height,
          ),
        );
        if (match) options.focus(match[0]);
      }
      return;
    }
    const range = chosen.getRangeAt(0);
    if (
      !layer.current.contains(range.startContainer) ||
      !layer.current.contains(range.endContainer)
    )
      return;
    const parts = task.textContentItemsStr,
      divs = task.textDivs;
    const selected = divs
      .map((div, index) => ({ div, index }))
      .filter(
        ({ div }) =>
          range.intersectsNode(div) &&
          div.firstChild?.nodeType === Node.TEXT_NODE,
      );
    if (!selected.length) return;
    const first = selected[0],
      last = selected[selected.length - 1];
    const local = (
      div: HTMLElement,
      node: Node,
      offset: number,
      fallback: number,
    ) => {
      if (!div.contains(node)) return fallback;
      const r = document.createRange();
      r.selectNodeContents(div);
      r.setEnd(node, offset);
      return r.toString().length;
    };
    const start =
      parts.slice(0, first.index).reduce((n, s) => n + s.length + 1, 0) +
      local(first.div, range.startContainer, range.startOffset, 0);
    const end =
      parts.slice(0, last.index).reduce((n, s) => n + s.length + 1, 0) +
      local(
        last.div,
        range.endContainer,
        range.endOffset,
        parts[last.index].length,
      );
    const raw = parts.join(" "),
      quote = raw.slice(start, end),
      rects = rectangles(range, element);
    if (!quote.trim() || !rects.length) return;
    if (quote.length > 10000 || rects.length > 100) {
      setError("Select a shorter passage on this page.");
      return;
    }
    setError("");
    setSelection({
      kind: "text",
      page,
      rects,
      quote,
      prefix: raw.slice(Math.max(0, start - 80), start),
      suffix: raw.slice(end, end + 80),
    });
  }
  function point(event: React.PointerEvent) {
    const bounds = surface.current!.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)),
      y: Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height)),
    };
  }
  function choose(anchor: AnchorInput) {
    options.select(anchor);
    setSelection(null);
    setAreaMode(false);
    window.getSelection()?.removeAllRanges();
  }
  const current = options.threads.filter((t) => projected[t.id]);
  const toolbar = (
    <div className="annotation-toolbar" aria-label="Paper comment tools">
      <div className="inline">
        <span>
          {options.reattaching
            ? "Select a new location for this discussion."
            : "Select text to comment, or mark an area."}
        </span>
        <button
          disabled={options.busy}
          aria-pressed={areaMode}
          onClick={() => {
            setAreaMode((v) => !v);
            setSelection(null);
            setError("");
          }}
        >
          {areaMode ? "Cancel area" : "Comment on area"}
        </button>
        {options.reattaching && (
          <button disabled={options.busy} onClick={options.cancelReattach}>
            Cancel reattachment
          </button>
        )}
      </div>

      {areaMode && (
        <div className="inline">
          <small>
            Drag a rectangle. With the area focused, arrow keys move it; Shift +
            arrows resize it.
          </small>
          <button
            className="primary"
            disabled={options.busy || area.width < 0.003 || area.height < 0.003}
            onClick={() =>
              choose({
                kind: "area",
                page,
                rects: [area],
                quote: "",
                prefix: "",
                suffix: "",
              })
            }
          >
            {options.reattaching
              ? "Use selected area"
              : "Add comment on selected area"}
          </button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
  return (
    <>
      {controls.current && createPortal(toolbar, controls.current)}
      <div
        className="paper-annotations"
        onMouseUp={capture}
        onKeyUp={() => capture()}
      >
        <div
          className="pdf-text-scale"
          style={{
            transform: `scale(${scale})`,
            width: base.width,
            height: base.height,
          }}
        >
          <div
            ref={layer}
            className="paper-text-layer"
            aria-label="Selectable manuscript text"
          />
        </div>
        {options.visible &&
          current.map((thread) => (
            <div key={thread.id}>
              {projected[thread.id].map((rect, n) => (
                <span
                  key={n}
                  data-anchor-id={thread.id}
                  className={
                    "paper-highlight " +
                    (thread.id === options.focused ? "selected " : "") +
                    (thread.resolved ? "resolved" : "")
                  }
                  style={percentRect(rect)}
                />
              ))}
              <button
                className={
                  "anchor-marker " +
                  (thread.id === options.focused ? "selected" : "")
                }
                style={{ top: projected[thread.id][0].y * 100 + "%", right: 0 }}
                aria-label={`Open ${thread.resolved ? "resolved " : ""}paper comment ${options.numbers[thread.id]}`}
                aria-controls={`discussion-${thread.id}`}
                aria-pressed={thread.id === options.focused}
                onMouseUp={(e) => e.stopPropagation()}
                onClick={() => options.focus(thread.id)}
              >
                {options.numbers[thread.id]}
              </button>
            </div>
          ))}
        {selection && !areaMode && (
          <div
            className="anchor-selection-actions"
            style={{
              left: Math.min(0.45, selection.rects[0].x) * 100 + "%",
              top:
                Math.min(
                  0.94,
                  selection.rects[selection.rects.length - 1].y +
                    selection.rects[selection.rects.length - 1].height +
                    0.008,
                ) *
                  100 +
                "%",
            }}
            onMouseUp={(e) => e.stopPropagation()}
          >
            <button
              className="primary"
              disabled={options.busy}
              onClick={() => choose(selection)}
            >
              {options.reattaching
                ? "Use selected text"
                : "Add comment on selected text"}
            </button>
            <button
              onClick={() => {
                setSelection(null);
                window.getSelection()?.removeAllRanges();
              }}
            >
              Clear selection
            </button>
          </div>
        )}
        {selection &&
          !areaMode &&
          selection.rects.map((rect, n) => (
            <span
              key={n}
              className="paper-highlight draft"
              style={percentRect(rect)}
            />
          ))}
        {areaMode && (
          <div
            className="area-picker"
            tabIndex={0}
            role="group"
            aria-label="Comment area selection"
            onPointerDown={(event) => {
              if (options.busy) return;
              event.currentTarget.focus();
              event.currentTarget.setPointerCapture(event.pointerId);
              drag.current = point(event);
              setArea({ ...drag.current, width: 0, height: 0 });
              event.preventDefault();
            }}
            onPointerMove={(event) => {
              if (drag.current)
                setArea(rectBetween(drag.current, point(event)));
            }}
            onPointerUp={() => {
              drag.current = null;
            }}
            onPointerCancel={() => {
              drag.current = null;
            }}
            onKeyDown={(event) => {
              if (!event.key.startsWith("Arrow") || options.busy) return;
              event.preventDefault();
              const dx =
                  event.key === "ArrowRight"
                    ? 0.01
                    : event.key === "ArrowLeft"
                      ? -0.01
                      : 0,
                dy =
                  event.key === "ArrowDown"
                    ? 0.01
                    : event.key === "ArrowUp"
                      ? -0.01
                      : 0;
              setArea((r) =>
                event.shiftKey
                  ? {
                      ...r,
                      width: Math.max(0.01, Math.min(1 - r.x, r.width + dx)),
                      height: Math.max(0.01, Math.min(1 - r.y, r.height + dy)),
                    }
                  : {
                      ...r,
                      x: Math.max(0, Math.min(1 - r.width, r.x + dx)),
                      y: Math.max(0, Math.min(1 - r.height, r.y + dy)),
                    },
              );
            }}
          >
            <span className="area-outline" style={percentRect(area)} />
          </div>
        )}
      </div>
    </>
  );
}
