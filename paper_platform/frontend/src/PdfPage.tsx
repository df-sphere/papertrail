import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import * as pdfjs from "pdfjs-dist";
import { PdfAnnotations, type AnnotationOptions } from "./PdfAnnotations";
import { renderPdfPage } from "./pdfRender";
import {
  PdfSearchHighlights,
  type PdfSearchState,
} from "./PdfSearchHighlights";

export type PageSize = { width: number; height: number };

export function PdfPage({
  doc,
  page,
  size,
  zoom,
  darkMode,
  originalColors,
  annotations,
  controls,
  navigate,
  root,
  lazy = false,
  search,
}: {
  doc: pdfjs.PDFDocumentProxy;
  page: number;
  size: PageSize;
  zoom: number;
  darkMode: boolean;
  originalColors: boolean;
  annotations?: AnnotationOptions;
  controls: RefObject<HTMLDivElement | null>;
  navigate: (page: number) => void;
  root: RefObject<HTMLDivElement | null>;
  lazy?: boolean;
  search?: PdfSearchState;
}) {
  const surface = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null),
    searchFollowed = useRef(-1);
  const [near, setNear] = useState(!lazy),
    [error, setError] = useState("");
  const renderIdentity = useMemo(
    () => ({}),
    [doc, page, zoom, darkMode, originalColors],
  );
  const [painted, setPainted] = useState<object | null>(null);
  const background = darkMode && !originalColors ? "#303438" : "#fff";
  useEffect(() => {
    if (!lazy) {
      setNear(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => setNear(entries[0].isIntersecting),
      { root: root.current, rootMargin: "850px 0px" },
    );
    if (surface.current) observer.observe(surface.current);
    return () => observer.disconnect();
  }, [lazy, root]);
  useEffect(() => {
    if (!near || !canvas.current) return;
    setError("");
    return renderPdfPage({
      doc,
      page,
      canvas: canvas.current,
      zoom,
      ratio: devicePixelRatio,
      gray: darkMode && !originalColors,
      ready: () => setPainted(renderIdentity),
      failed: () => setError("Unable to render this page."),
    });
  }, [doc, page, zoom, darkMode, originalColors, near]);
  return (
    <div
      className="pdf-page-surface"
      data-pdf-page={page}
      aria-busy={near && painted !== renderIdentity}
      ref={surface}
      style={{
        width: size.width * zoom,
        maxWidth: zoom > 1 ? "none" : "100%",
        aspectRatio: `${size.width} / ${size.height}`,
        backgroundColor: background,
      }}
    >
      {near ? (
        <canvas
          ref={canvas}
          aria-label={`Manuscript page ${page}`}
          style={{
            width: "100%",
            backgroundColor: background,
            visibility: painted === renderIdentity ? "visible" : "hidden",
          }}
        />
      ) : (
        <span className="pdf-page-placeholder">Page {page}</span>
      )}
      {error && <p role="alert">{error}</p>}
      {near && search?.matches.some((m) => m.page === page) && (
        <PdfSearchHighlights
          doc={doc}
          page={page}
          surface={surface}
          root={root}
          search={search}
          followed={searchFollowed}
        />
      )}
      {annotations && (
        <PdfAnnotations
          doc={doc}
          page={page}
          surface={surface}
          controls={controls}
          options={annotations}
          navigate={navigate}
        />
      )}
    </div>
  );
}
