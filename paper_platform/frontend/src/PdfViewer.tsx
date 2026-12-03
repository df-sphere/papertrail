import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Search } from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import type { PdfNavigation } from "./previewNavigation";
import type { AnnotationOptions } from "./PdfAnnotations";
import { PdfPage, type PageSize } from "./PdfPage";
import { textPage, strings } from "./pdfText";
import { textMatches } from "./textSearch";
import type { PdfSearchState } from "./PdfSearchHighlights";
import { readingPage } from "./paperReading";
import { ZoomControl } from "./ZoomControl";
import { pdfDownloadUrl } from "./paperFile";
export function Pdf({
  url,
  navigation,
  preservePage = false,
  darkMode,
  originalColors,
  setOriginalColors,
  preferenceSaving,
  annotations,
  pageChanged,
  continuousReading,
  zoomPercent,
  setZoomPercent,
  preferenceError,
  downloadName,
}: {
  downloadName: string;
  zoomPercent: number;
  setZoomPercent: (value: number) => void;
  preferenceError: string;
  pageChanged?: (page: number) => void;
  continuousReading?: boolean;
  annotations?: AnnotationOptions;
  url: string;
  navigation?: PdfNavigation;
  preservePage?: boolean;
  darkMode: boolean;
  originalColors: boolean;
  setOriginalColors: (value: boolean) => void;
  preferenceSaving: boolean;
}) {
  const zoom = zoomPercent / 100;
  const searchSequence = useRef(0);
  const [highlights, setHighlights] = useState<PdfSearchState>({
    matches: [],
    active: 0,
    request: 0,
  });
  const annotationControls = useRef<HTMLDivElement>(null);
  const [sizes, setSizes] = useState<PageSize[]>([]);
  const continuous =
    continuousReading ?? (!!annotations && !annotations.visible);
  const changed = useRef(pageChanged);
  changed.current = pageChanged;
  const scroll = useRef<HTMLDivElement>(null),
    pageRef = useRef(1),
    navigationRef = useRef(navigation),
    appliedRequest = useRef(-1),
    loadedUrl = useRef(""),
    currentDoc = useRef<pdfjs.PDFDocumentProxy | null>(null);
  const [doc, setDoc] = useState<pdfjs.PDFDocumentProxy | null>(null),
    [page, setPage] = useState(1),
    [error, setError] = useState(""),
    [query, setQuery] = useState(""),
    [searchResult, setSearchResult] = useState("");
  pageRef.current = page;
  navigationRef.current = navigation;
  currentDoc.current = doc;
  useEffect(() => {
    setDoc(null);
    setSizes([]);
    loadedUrl.current = "";
    if (!preservePage) setPage(1);
    setError("");
    setSearchResult("");
    ++searchSequence.current;
    setHighlights({ matches: [], active: 0, request: searchSequence.current });
    const task = pdfjs.getDocument({ url });
    let live = true;
    task.promise
      .then((d) => {
        if (!live) return;
        const target = navigationRef.current;
        const follow = target && target.request !== appliedRequest.current;
        if (follow && target.exact && target.page > d.numPages) {
          setError(
            `The linked page ${target.page} is not present in this PDF. Edit the section to correct its paper link.`,
          );
        }
        setPage(
          Math.min(
            d.numPages,
            Math.max(
              1,
              follow ? target.page : preservePage ? pageRef.current : 1,
            ),
          ),
        );
        if (follow) appliedRequest.current = target.request;
        loadedUrl.current = url;
        setDoc(d);
        void Promise.all(
          Array.from({ length: d.numPages }, async (_, index) => {
            const p = await d.getPage(index + 1),
              view = p.getViewport({ scale: 1.15 });
            return { width: view.width, height: view.height };
          }),
        )
          .then((values) => {
            if (live) setSizes(values);
          })
          .catch(() => {
            if (live) setError("Unable to read the PDF page sizes.");
          });
      })
      .catch((e) => {
        if (live) setError(String(e));
      });
    return () => {
      live = false;
      void task.destroy();
    };
  }, [url]);
  useEffect(() => {
    if (
      !doc ||
      loadedUrl.current !== url ||
      !navigation ||
      navigation.request === appliedRequest.current
    )
      return;
    appliedRequest.current = navigation.request;
    if (navigation.exact && navigation.page > doc.numPages) {
      setError(
        `The linked page ${navigation.page} is not present in this PDF. Edit the section to correct its paper link.`,
      );
      return;
    }
    goTo(Math.min(doc.numPages, Math.max(1, navigation.page)));
  }, [doc, url, navigation]);
  function scrollToPage(number: number) {
    const container = scroll.current;
    const element = container?.querySelector<HTMLElement>(
      `[data-pdf-page="${number}"]`,
    );
    if (container && element)
      container.scrollTop +=
        element.getBoundingClientRect().top -
        container.getBoundingClientRect().top -
        25;
  }
  function goTo(number: number) {
    setPage(number);
    if (continuous) requestAnimationFrame(() => scrollToPage(number));
  }
  useLayoutEffect(() => {
    if (!sizes.length) return;
    if (continuous) scrollToPage(pageRef.current);
    else if (scroll.current) scroll.current.scrollTop = 0;
  }, [continuous, sizes, zoom]);
  useEffect(() => {
    if (!continuous && scroll.current) scroll.current.scrollTop = 0;
    if (doc) changed.current?.(page);
  }, [page, doc, continuous, annotations?.context]);
  useEffect(() => {
    if (!continuous || !sizes.length || !scroll.current) return;
    const container = scroll.current;
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const bounds = container.getBoundingClientRect();
        const pages = Array.from(
          container.querySelectorAll<HTMLElement>("[data-pdf-page]"),
        ).map((el) => {
          const box = el.getBoundingClientRect();
          return {
            page: Number(el.dataset.pdfPage),
            top: box.top,
            bottom: box.bottom,
          };
        });
        setPage(readingPage(pages, bounds.top, bounds.bottom, pageRef.current));
      });
    };
    container.addEventListener("scroll", update, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      container.removeEventListener("scroll", update);
    };
  }, [continuous, sizes]);
  function selectMatch(index: number, state = highlights) {
    if (!state.matches.length) return;
    const active = (index + state.matches.length) % state.matches.length;
    const match = state.matches[active];
    setHighlights({ ...state, active, request: ++searchSequence.current });
    goTo(match.page);
    setSearchResult(
      state.matches.length === 1
        ? `Match on page ${match.page}`
        : `Match ${active + 1} of ${state.matches.length} · page ${match.page}`,
    );
  }
  async function search() {
    if (!doc || !query.trim()) return;
    const sequence = ++searchSequence.current;
    setSearchResult("Searching…");
    try {
      const matches: PdfSearchState["matches"] = [];
      for (let i = 1; i <= doc.numPages; i++) {
        const content = await textPage(doc, i);
        if (currentDoc.current !== doc || sequence !== searchSequence.current)
          return;
        for (const match of textMatches(strings(content).join(" "), query))
          matches.push({ ...match, page: i, id: matches.length });
      }
      const next = { matches, active: 0, request: sequence };
      if (matches.length) selectMatch(0, next);
      else {
        setHighlights(next);
        setSearchResult(
          "No matching text. Scanned pages may lack searchable text.",
        );
      }
    } catch {
      if (currentDoc.current === doc && sequence === searchSequence.current)
        setSearchResult("Could not search this PDF. Please try again.");
    }
  }
  return (
    <div className="pdf">
      <div className="pdf-tools">
        <div className="inline">
          <button
            type="button"
            className="icon"
            aria-label="Previous page"
            disabled={!doc || page === 1}
            onClick={() => goTo(page - 1)}
          >
            <ChevronLeft size={17} />
          </button>
          <span aria-label="Current PDF page">
            {page} / {doc?.numPages || "–"}
          </span>
          <button
            type="button"
            className="icon"
            aria-label="Next page"
            disabled={!doc || page === doc.numPages}
            onClick={() => goTo(page + 1)}
          >
            <ChevronRight size={17} />
          </button>
        </div>
        <ZoomControl
          value={zoomPercent}
          change={setZoomPercent}
          disabled={preferenceSaving}
        />
        {darkMode && (
          <label className="checkbox-label pdf-colors">
            <input
              type="checkbox"
              checked={originalColors}
              disabled={preferenceSaving}
              onChange={(e) => setOriginalColors(e.target.checked)}
            />
            Original page colors
          </label>
        )}
        <a
          href={pdfDownloadUrl(url, downloadName)}
          download={downloadName}
          className="icon"
          aria-label="Download manuscript"
        >
          <Download size={18} />
        </a>
      </div>
      {preferenceError && (
        <p className="banner error" role="alert">
          {preferenceError}
        </p>
      )}
      <div className="pdf-search" role="search" aria-label="Find in PDF">
        <Search size={15} />
        <input
          aria-label="Search manuscript"
          placeholder="Find text in manuscript"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setSearchResult("");
            setHighlights({
              matches: [],
              active: 0,
              request: ++searchSequence.current,
            });
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void search();
            }
          }}
        />
        <button type="button" onClick={() => void search()}>
          Find
        </button>
        <button
          type="button"
          aria-label="Previous PDF match"
          disabled={!highlights.matches.length}
          onClick={() => selectMatch(highlights.active - 1)}
        >
          ‹
        </button>
        <button
          type="button"
          aria-label="Next PDF match"
          disabled={!highlights.matches.length}
          onClick={() => selectMatch(highlights.active + 1)}
        >
          ›
        </button>
        <small role="status">{searchResult}</small>
      </div>
      {annotations && <div ref={annotationControls} />}
      <div
        className={"pdf-pages" + (continuous ? " pdf-continuous" : "")}
        ref={scroll}
        aria-label="Manuscript pages"
      >
        {error ? (
          <p role="alert">{error}</p>
        ) : !doc ? (
          <p>Loading manuscript…</p>
        ) : null}
        {doc && !sizes.length && !error && <p>Preparing pages…</p>}
        {doc &&
          sizes.length > 0 &&
          (continuous ? (
            sizes.map((size, index) => (
              <PdfPage
                key={index + 1}
                doc={doc}
                page={index + 1}
                size={size}
                zoom={zoom}
                darkMode={darkMode}
                originalColors={originalColors}
                root={scroll}
                lazy
                annotations={page === index + 1 ? annotations : undefined}
                search={highlights}
                controls={annotationControls}
                navigate={goTo}
              />
            ))
          ) : (
            <PdfPage
              key="single"
              doc={doc}
              page={page}
              size={sizes[page - 1]}
              zoom={zoom}
              darkMode={darkMode}
              originalColors={originalColors}
              root={scroll}
              annotations={annotations}
              search={highlights}
              controls={annotationControls}
              navigate={goTo}
            />
          ))}
      </div>
    </div>
  );
}
