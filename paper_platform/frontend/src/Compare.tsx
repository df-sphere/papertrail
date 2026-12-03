import { useEffect, useState, type ReactNode } from "react";
import { ArrowLeftRight, Download, FileDiff, X } from "lucide-react";
import {
  branchCommits,
  patchLineKind,
  type ComparisonCommit,
} from "./comparison";
import type { Branch } from "./Review";

type Patch = { text: string; truncated: boolean };
type Comparison = {
  from: ComparisonCommit;
  to: ComparisonCommit;
  files: { path: string; status: string; patch: Patch; formatted: boolean }[];
  raw_patch: Patch;
  pdf_changed: boolean;
  pdfs: {
    from: { sha256: string; name: string } | null;
    to: { sha256: string; name: string } | null;
  };
};
type Selection = { branch: string; commit: string };

export function CompareCommits({
  paperId,
  records,
  branches,
  initialBranch,
  current,
  request,
  close,
  zoomPercent,
  renderPdf,
}: {
  zoomPercent: number;
  renderPdf: (url: string) => ReactNode;
  paperId: string;
  records: ComparisonCommit[];
  branches: Branch[];
  initialBranch: string;
  current: ComparisonCommit;
  request: <T>(path: string) => Promise<T>;
  close: () => void;
}) {
  const [showPdfPreviews, setShowPdfPreviews] = useState(false);
  const [from, setFrom] = useState<Selection>({
    branch: initialBranch,
    commit: current.parent || current.id,
  });
  const [to, setTo] = useState<Selection>({
    branch: initialBranch,
    commit: current.id,
  });
  const [comparison, setResult] = useState<Comparison | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [file, setFile] = useState(""),
    [attempt, setAttempt] = useState(0);
  // Hide an old response in the same render as a selection change, before the
  // next request effect runs. Never label an old patch with the new selectors.
  const result =
    comparison?.from.id === from.commit && comparison?.to.id === to.commit
      ? comparison
      : null;
  useEffect(() => {
    let live = true;
    setResult(null);
    setError("");
    setBusy(true);
    request<Comparison>(
      `papers/${paperId}/compare/?${new URLSearchParams({ from: from.commit, to: to.commit })}`,
    )
      .then((value) => {
        if (!live) return;
        setResult(value);
        setFile(
          value.files.find((f) => f.path.startsWith("manuscript."))?.path ||
            value.files[0]?.path ||
            "",
        );
      })
      .catch((e) => {
        if (live) setError(e.message);
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [paperId, from.commit, to.commit, attempt]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [close]);

  function selector(
    label: string,
    selected: Selection,
    set: (s: Selection) => void,
  ) {
    const head = branches.find((b) => b.name === selected.branch)?.head;
    const eligible = branchCommits(records, head);
    const record = records.find((r) => r.id === selected.commit);
    return (
      <section className="compare-choice">
        <h3>{label === "From" ? "From · original" : "To · compare against"}</h3>
        <label>
          {label} branch
          <select
            aria-label={`${label} branch`}
            autoFocus={label === "From"}
            value={selected.branch}
            onChange={(e) => {
              const branch = e.target.value;
              const nextHead = branches.find((b) => b.name === branch)?.head;
              set({ branch, commit: nextHead || selected.commit });
            }}
          >
            <option value="">All branches</option>
            {branches.map((b) => (
              <option key={b.name} value={b.name}>
                {b.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {label} commit
          <select
            aria-label={`${label} commit`}
            value={selected.commit}
            onChange={(e) => set({ ...selected, commit: e.target.value })}
          >
            {eligible.map((r) => (
              <option key={r.id} value={r.id}>
                #{r.sequence} · {r.git_commit.slice(0, 8)} · {r.note} ·{" "}
                {r.branch}
              </option>
            ))}
          </select>
        </label>
        {record && (
          <div className="compare-attribution">
            <strong>{record.actor.label}</strong> ·{" "}
            {new Date(record.created_at).toLocaleString()}
            <code title={record.git_commit}>Git {record.git_commit}</code>
          </div>
        )}
      </section>
    );
  }
  const selectedFile = result?.files.find((f) => f.path === file);
  const patch = file === "raw" ? result?.raw_patch : selectedFile?.patch;
  function download() {
    if (!result || result.raw_patch.truncated) return;
    const url = URL.createObjectURL(
      new Blob([result.raw_patch.text], { type: "text/plain;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = `${result.from.git_commit.slice(0, 8)}-${result.to.git_commit.slice(0, 8)}.diff`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <div
      className="paper-editor-overlay compare-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Compare commits"
    >
      <header className="paper-editor-header">
        <div>
          <span className="eyebrow">REVISION COMPARISON</span>
          <h2>
            <FileDiff size={20} /> Git diff
          </h2>
        </div>
        <div className="editor-actions">
          <button
            onClick={() => {
              setFrom(to);
              setTo(from);
            }}
          >
            <ArrowLeftRight size={16} /> Swap revisions
          </button>
          <button onClick={close}>
            <X size={16} /> Close comparison
          </button>
        </div>
      </header>
      <div className="compare-content">
        <p className="muted">
          Compare any two saved commits in this paper. Branch lists include
          inherited commits and merge parents. Additions are in To; removals are
          from From.
        </p>
        <div className="compare-selectors">
          {selector("From", from, setFrom)}
          {selector("To", to, setTo)}
        </div>
        {(busy || (!result && !error)) && (
          <p role="status">Comparing commits…</p>
        )}
        {error && (
          <div className="banner error" role="alert">
            {error}
            <button onClick={() => setAttempt(attempt + 1)}>
              Retry comparison
            </button>
          </div>
        )}
        {result && (
          <>
            <div className="section-heading compare-result-heading">
              <div>
                <h3>
                  {result.files.length
                    ? `${result.files.length} changed file${result.files.length === 1 ? "" : "s"}`
                    : "No content differences"}
                </h3>
                <p>
                  #{result.from.sequence} → #{result.to.sequence} ·{" "}
                  {result.from.branch} → {result.to.branch}
                </p>
              </div>
              {!!result.files.length && (
                <button
                  onClick={download}
                  disabled={result.raw_patch.truncated}
                  title={
                    result.raw_patch.truncated
                      ? "The raw patch exceeds the preview limit. Export paper history for the complete content."
                      : "Download the exact Git diff"
                  }
                >
                  <Download size={15} /> Download Git patch
                </button>
              )}
            </div>
            {(result.pdfs.from || result.pdfs.to) && (
              <div className="compare-pdfs">
                <strong>
                  {result.pdf_changed ? "PDF changed" : "PDF unchanged"}
                </strong>
                {(["from", "to"] as const).map((side) => (
                  <span key={side}>
                    {result.pdfs[side] ? (
                      <a
                        href={`/api/papers/${paperId}/artifacts/${result.pdfs[side]!.sha256}/#zoom=${zoomPercent}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open {side === "from" ? "From" : "To"} PDF
                      </a>
                    ) : (
                      `No ${side === "from" ? "From" : "To"} PDF`
                    )}
                  </span>
                ))}
                <button
                  type="button"
                  onClick={() => setShowPdfPreviews((value) => !value)}
                  aria-expanded={showPdfPreviews}
                >
                  {showPdfPreviews ? "Hide PDF previews" : "Preview PDFs"}
                </button>
                <small>
                  PDF files are compared by content hash; text changes appear in
                  manuscript source when available.
                </small>
              </div>
            )}
            {showPdfPreviews && (
              <section
                className="compare-pdf-previews"
                aria-label="Compared PDFs"
              >
                {(["from", "to"] as const).map(
                  (side) =>
                    result.pdfs[side] && (
                      <div key={side}>
                        <h4>{side === "from" ? "From PDF" : "To PDF"}</h4>
                        {renderPdf(
                          `/api/papers/${paperId}/artifacts/${result.pdfs[side]!.sha256}/`,
                        )}
                      </div>
                    ),
                )}
              </section>
            )}
            {!result.files.length ? (
              <p className="compare-empty">
                These commits contain the same files.
              </p>
            ) : (
              <>
                <div className="compare-files" aria-label="Changed files">
                  {result.files.map((f) => (
                    <button
                      key={f.path}
                      aria-pressed={file === f.path}
                      onClick={() => setFile(f.path)}
                    >
                      <span className="tag">
                        {f.status === "A"
                          ? "Added"
                          : f.status === "D"
                            ? "Deleted"
                            : "Modified"}
                      </span>
                      {f.path}
                    </button>
                  ))}
                  <button
                    aria-pressed={file === "raw"}
                    onClick={() => setFile("raw")}
                  >
                    Raw Git patch
                  </button>
                </div>
                {selectedFile?.formatted && (
                  <p className="muted">
                    Workspace snapshot formatted for readability. The raw Git
                    patch preserves the exact stored files.
                  </p>
                )}
                {patch?.truncated && (
                  <p className="banner" role="status">
                    This diff exceeds the preview limit and has been shortened.
                    Open the revisions or export paper history to inspect the
                    complete content.
                  </p>
                )}
                {patch && (
                  <pre className="compare-patch" aria-label="Commit diff">
                    {patch.text.split("\n").map((line, i) => (
                      <span key={i} className={patchLineKind(line)}>
                        {line || " "}
                        {"\n"}
                      </span>
                    ))}
                  </pre>
                )}
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
