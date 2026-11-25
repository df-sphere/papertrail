import React, { useEffect, useRef, useState } from "react";
import * as pdfjs from "pdfjs-dist";
import { type EvidenceFile, type EvidenceUpload } from "./evidence";

import { useEvidenceUrl } from "./ArtifactContext";

export function ChartFigure({
  file,
  paperId,
  upload,
  title,
}: {
  file: EvidenceFile;
  paperId: string;
  upload?: EvidenceUpload;
  title: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [error, setError] = useState(""),
    [loading, setLoading] = useState(false);
  const evidenceUrl = useEvidenceUrl();
  const url = evidenceUrl(paperId, file);
  const localData = upload?.content_base64;
  useEffect(() => {
    setError("");
    if (file.media_type !== "application/pdf") return;
    setLoading(true);
    let active = true;
    const task = pdfjs.getDocument(
      localData
        ? {
            data: Uint8Array.from(atob(localData), (char) =>
              char.charCodeAt(0),
            ),
          }
        : { url },
    );
    void task.promise
      .then(async (document) => {
        const page = await document.getPage(1);
        if (!active || !canvas.current) return;
        const base = page.getViewport({ scale: 1 });
        const viewport = page.getViewport({
          scale: Math.min(1.5, 1100 / base.width),
        });
        const target = canvas.current;
        target.width = viewport.width;
        target.height = viewport.height;
        const context = target.getContext("2d");
        if (!context) throw new Error("Chart canvas is unavailable");
        await page.render({ canvasContext: context, canvas: target, viewport })
          .promise;
        if (active) setLoading(false);
      })
      .catch((error) => {
        if (active) {
          setError(error.message || "Could not display the chart PDF");
          setLoading(false);
        }
      });
    return () => {
      active = false;
      void task.destroy();
    };
  }, [url, file.media_type, localData]);
  return (
    <div className="chart-figure">
      {file.media_type === "application/pdf" ? (
        <>
          <canvas ref={canvas} role="img" aria-label={title} />
          {loading && <small>Rendering chart…</small>}
        </>
      ) : (
        <img
          src={localData ? `data:${file.media_type};base64,${localData}` : url}
          alt={title}
          onError={() =>
            setError("Could not display this chart. Check the uploaded file.")
          }
        />
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
