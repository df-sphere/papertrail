import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Request } from "./AgentPermissions";

/** Mounted per proposal revision so an old compilation cannot label a newer draft. */
export function PaperComparison({
  paperId,
  endpoint,
  revision,
  before,
  changed,
  blocked,
  request,
  renderPdf,
}: {
  paperId: string;
  endpoint: string;
  revision: number;
  before?: string;
  changed: boolean;
  blocked: boolean;
  request: Request;
  renderPdf: (url: string) => ReactNode;
}) {
  const [pdf, setPdf] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const latestRequest = useRef(request);
  latestRequest.current = request;
  useEffect(() => {
    if (blocked || (!changed && !attempt)) return;
    const controller = new AbortController();
    let url = "";
    setBusy(true);
    setError("");
    setPdf("");
    void latestRequest
      .current<{ pdf_base64: string; revision: number }>(
        endpoint + "preview/",
        "POST",
        { expected_revision: revision },
        undefined,
        { signal: controller.signal },
      )
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.revision !== revision)
          throw new Error("The draft changed. Reload its latest revision.");
        const bytes = Uint8Array.from(atob(result.pdf_base64), (c) =>
          c.charCodeAt(0),
        );
        url = URL.createObjectURL(
          new Blob([bytes], { type: "application/pdf" }),
        );
        setPdf(url);
      })
      .catch((problem) => {
        if (!controller.signal.aborted) setError((problem as Error).message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [endpoint, revision, changed, blocked, attempt]);
  return (
    <section className="paper-comparison" aria-label="Paper comparison">
      <div className="inline">
        <button
          type="button"
          disabled={blocked || busy}
          onClick={() => setAttempt((n) => n + 1)}
        >
          {busy
            ? "Preparing paper comparison…"
            : error
              ? "Retry paper preview"
              : "Compile proposed paper"}
        </button>
        {busy && (
          <span role="status">
            Compiling revision {revision} for comparison…
          </span>
        )}
      </div>
      {error && (
        <div className="banner error" role="alert">
          <strong>Paper preview could not compile.</strong>
          <pre>{error}</pre>
          <p>
            The source diff is available above. Edit the staged paper to fix it,
            then save the draft.
          </p>
        </div>
      )}
      <div className="staging-columns">
        {before && (
          <div>
            <h4>Current paper</h4>
            {renderPdf(`/api/papers/${paperId}/artifacts/${before}/`)}
          </div>
        )}
        {(changed || pdf) && (
          <div>
            <h4>Proposed paper · revision {revision}</h4>
            {pdf ? (
              renderPdf(pdf)
            ) : (
              <p>
                {blocked
                  ? "Refresh the comparison or resolve its conflicts to preview this revision."
                  : busy
                    ? "Preparing the proposed PDF…"
                    : error
                      ? "Fix the source to render this paper."
                      : "Preparing preview…"}
              </p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
