import { useEffect, useRef, useState, type RefObject } from "react";
import * as pdfjs from "pdfjs-dist";
import { PdfAnnotations, type AnnotationOptions } from "./PdfAnnotations";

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
}) {
  const surface = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null);
  const [near, setNear] = useState(!lazy),
    [error, setError] = useState("");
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
    if (!near) return;
    let live = true,
      render: pdfjs.RenderTask | undefined;
    setError("");
    doc
      .getPage(page)
      .then((p) => {
        if (!live || !canvas.current) return;
        const viewport = p.getViewport({ scale: zoom * 1.15 }),
          c = canvas.current;
        c.width = viewport.width * devicePixelRatio;
        c.height = viewport.height * devicePixelRatio;
        render = p.render({
          canvas: c,
          viewport,
          pageColors:
            darkMode && !originalColors
              ? { background: "#303438", foreground: "#edf0f2" }
              : undefined,
          transform:
            devicePixelRatio === 1
              ? undefined
              : [devicePixelRatio, 0, 0, devicePixelRatio, 0, 0],
        });
        return render.promise;
      })
      .catch((e) => {
        if (live && e.name !== "RenderingCancelledException")
          setError("Unable to render this page.");
      });
    return () => {
      live = false;
      render?.cancel();
    };
  }, [doc, page, zoom, darkMode, originalColors, near]);
  return (
    <div
      className="pdf-page-surface"
      data-pdf-page={page}
      ref={surface}
      style={{
        width: size.width * zoom,
        maxWidth: zoom > 1 ? "none" : "100%",
        aspectRatio: `${size.width} / ${size.height}`,
      }}
    >
      {near ? (
        <canvas
          ref={canvas}
          aria-label={`Manuscript page ${page}`}
          style={{ width: "100%" }}
        />
      ) : (
        <span className="pdf-page-placeholder">Page {page}</span>
      )}
      {error && <p role="alert">{error}</p>}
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
