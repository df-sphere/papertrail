import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";

// PDF.js can paint a white intermediate frame before applying pageColors.
// Keep that work off screen and publish the finished pixels in one step.
export function renderPdfPage({
  doc,
  page,
  canvas,
  zoom,
  ratio,
  gray,
  ready,
  failed,
  createCanvas = () => document.createElement("canvas"),
}: {
  doc: PDFDocumentProxy;
  page: number;
  canvas: HTMLCanvasElement;
  zoom: number;
  ratio: number;
  gray: boolean;
  ready: () => void;
  failed: (problem: unknown) => void;
  createCanvas?: () => HTMLCanvasElement;
}) {
  let disposed = false;
  let task: RenderTask | undefined;
  const buffer = createCanvas();
  void (async () => {
    try {
      const source = await doc.getPage(page);
      if (disposed) return;
      const viewport = source.getViewport({ scale: zoom * 1.15 });
      buffer.width = viewport.width * ratio;
      buffer.height = viewport.height * ratio;
      task = source.render({
        canvas: buffer,
        viewport,
        pageColors: gray
          ? { background: "#303438", foreground: "#edf0f2" }
          : undefined,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      });
      await task.promise;
      if (disposed) return;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Canvas rendering is unavailable.");
      canvas.width = buffer.width;
      canvas.height = buffer.height;
      context.drawImage(buffer, 0, 0);
      ready();
    } catch (problem) {
      if (!disposed) failed(problem);
    } finally {
      // PDF.js cancel() may run endDrawing again even after success. Never
      // cancel a finished task after releasing its temporary canvas.
      task = undefined;
      buffer.width = 0;
      buffer.height = 0;
    }
  })();
  return () => {
    disposed = true;
    task?.cancel();
  };
}
