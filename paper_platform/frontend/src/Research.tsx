import React, { useEffect, useRef, useState } from "react";
import { FileDiff, MessageSquare, Pencil, Plus, X } from "lucide-react";
import type { Experiment, SectionTab } from "./sections";
import { EvidenceEditor, EvidenceView } from "./Evidence";
import { EvidencePreview } from "./EvidencePreview";
import { useEditorDraft, EditorDraftStatus } from "./EditorDraft";
import type { Request } from "./chatState";
import {
  emptyEvidence,
  evidenceValidation,
  pendingUploads,
  readEvidenceFile,
  type EvidenceUpload,
} from "./evidence";
import { sourceDiff, type DiffLine } from "./latexSource";

type Save = (
  command: Record<string, unknown>,
  note: string,
  base: string,
  uploads?: EvidenceUpload[],
) => Promise<void>;

export function ExperimentForm({
  experiment,
  tabs,
  initialTab,
  base,
  save,
  close,
  paperId,
  staging = false,
  request,
  branch = "master",
  draftBase,
  proposalId,
}: {
  request?: Request;
  branch?: string;
  draftBase?: string;
  proposalId?: string;
  staging?: boolean;
  experiment?: Experiment;
  tabs: SectionTab[];
  initialTab?: string;
  base: string;
  save: Save;
  close: () => void;
  paperId: string;
}) {
  const [pinnedBase] = useState(base);
  const [scripts, setScripts] = useState(experiment?.scripts || []);
  const [evidence, setEvidence] = useState(() =>
    structuredClone(experiment?.evidence || emptyEvidence()),
  );
  const [uploads, setUploads] = useState<Record<string, EvidenceUpload>>({});
  const [readingFiles, setReadingFiles] = useState(0);
  const [diff, setDiff] = useState<DiffLine[] | null>(null);
  useEffect(() => setDiff(null), [scripts, evidence]);
  const formRef = useRef<HTMLFormElement>(null);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [fields, setFields] = useState<Record<string, string | string[]>>({
    title: experiment?.title || "",
    question: experiment?.question || "",
    summary: experiment?.summary || "",
    conclusions: experiment?.conclusions || "",
    metrics: experiment?.metrics.length
      ? JSON.stringify(experiment.metrics, null, 2)
      : "",
    note: experiment
      ? "Updated experiment evidence"
      : "Added evidence for review",
    tab_ids: experiment?.tab_ids || (initialTab ? [initialTab] : []),
  });
  function captureFields() {
    if (!formRef.current) return;
    const data = new FormData(formRef.current);
    setFields(
      Object.fromEntries([
        ...[
          "title",
          "question",
          "summary",
          "conclusions",
          "metrics",
          "note",
        ].map((name) => [name, String(data.get(name) || "")]),
        ["tab_ids", data.getAll("tab_ids").map(String)],
      ]),
    );
  }
  const sharedDraft = useEditorDraft({
    paperId,
    branch,
    base: draftBase || base,
    kind: "experiment",
    target: [proposalId, experiment?.id].filter(Boolean).join(":"),
    proposalId,
    request,
    blocked: !!readingFiles,
    payload: { fields, evidence, scripts, uploads },
    apply: (payload) => {
      const next = payload.fields as Record<string, string | string[]>;
      setFields(next);
      setEvidence(payload.evidence as typeof evidence);
      setScripts(payload.scripts as typeof scripts);
      setUploads(payload.uploads as typeof uploads);
      setDiff(null);
      setError("");
      if (formRef.current)
        for (const element of Array.from(formRef.current.elements)) {
          if (!(
            element instanceof HTMLInputElement ||
            element instanceof HTMLTextAreaElement
          ))
            continue;
          if (element.name === "tab_ids" && element instanceof HTMLInputElement)
            element.checked = ((next.tab_ids as string[]) || []).includes(
              element.value,
            );
          else if (Object.hasOwn(next, element.name))
            element.value = String(next[element.name]);
        }
    },
  });
  function draft(form: FormData) {
    let metrics;
    try {
      metrics = JSON.parse(String(form.get("metrics") || "[]"));
    } catch {
      throw new Error("Measurements must be a valid JSON array.");
    }
    const validation = evidenceValidation(evidence);
    if (validation) throw new Error(validation);
    return {
      type: "experiment",
      ...(experiment ? { id: experiment.id } : {}),
      title: String(form.get("title")),
      question: String(form.get("question")),
      summary: String(form.get("summary")),
      conclusions: String(form.get("conclusions")),
      metrics,
      scripts,
      tab_ids: form.getAll("tab_ids"),
      ...(experiment?.evidence ||
      evidence.subsections.length ||
      Object.keys(evidence.reproductions).length
        ? { evidence }
        : {}),
    };
  }
  function reviewText(value: Record<string, unknown>) {
    const editable = {
      title: "",
      question: "",
      summary: "",
      conclusions: "",
      metrics: [],
      scripts: [],
      tab_ids: [],
      evidence: emptyEvidence(),
      ...value,
    };
    const clean = Object.fromEntries(
      Object.entries(editable).filter(
        ([key]) =>
          !["type", "id", "actor", "number", "status", "deleted"].includes(key),
      ),
    );
    function stable(value: unknown): unknown {
      if (Array.isArray(value)) return value.map(stable);
      if (value && typeof value === "object")
        return Object.fromEntries(
          Object.entries(value)
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([k, v]) => [k, stable(v)]),
        );
      return value;
    }
    return JSON.stringify(stable(clean), null, 2);
  }
  return (
    <form
      className="editor-form experiment-editor-form"
      ref={formRef}
      onChange={() => {
        setDiff(null);
        captureFields();
      }}
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setError("");
        setBusy(true);
        try {
          if (request) await sharedDraft.prepareCommit();
          await save(
            draft(form),
            String(form.get("note")),
            pinnedBase,
            pendingUploads(evidence, uploads),
          );
          await sharedDraft.finish();
          // Staging may have already unmounted this editor after saving. Its
          // delayed buffer cleanup must not close a subsequently opened editor.
          if (mounted.current) close();
        } catch (error) {
          setError((error as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <EditorDraftStatus draft={sharedDraft} />
      <label>
        Title
        <input
          name="title"
          required
          maxLength={240}
          defaultValue={experiment?.title}
        />
      </label>
      <label>
        Research question or narrative evidence
        <textarea
          name="question"
          aria-label="Research question or narrative evidence"
          required
          maxLength={3000}
          defaultValue={experiment?.question}
          placeholder="What is this experiment trying to establish?"
        />
      </label>
      <label>
        Summary
        <textarea
          name="summary"
          aria-label="Summary"
          maxLength={10000}
          defaultValue={experiment?.summary}
          placeholder="Describe the method and observed results."
        />
      </label>
      <label>
        Conclusions
        <textarea
          name="conclusions"
          aria-label="Conclusions"
          maxLength={10000}
          defaultValue={experiment?.conclusions}
          placeholder="Explain what the evidence supports and its limitations."
        />
      </label>
      {tabs.length > 0 && (
        <fieldset className="tab-choices">
          <legend>Experiment sections</legend>
          <small>
            Link this experiment to one or more sections. It also appears in
            Experiments.
          </small>
          {tabs.map((tab) => (
            <label className="checkbox-label" key={tab.id}>
              <input
                type="checkbox"
                name="tab_ids"
                value={tab.id}
                defaultChecked={(
                  experiment?.tab_ids || (initialTab ? [initialTab] : [])
                ).includes(tab.id)}
              />
              {tab.title}
            </label>
          ))}
        </fieldset>
      )}
      <label>
        Optional structured measurements (JSON)
        <textarea
          name="metrics"
          aria-label="Optional structured measurements (JSON)"
          className="code-input"
          defaultValue={
            experiment?.metrics.length
              ? JSON.stringify(experiment.metrics, null, 2)
              : ""
          }
          placeholder='[{"name":"Score","value":0.8,"unit":"ratio","group":"test","reference":"baseline","aggregation":"mean","run_id":"run-01"}]'
        />
      </label>
      <small>
        JSON is a structured text format. These values supply the chart and
        table; leave blank for narrative evidence. Results enter as unverified.
      </small>
      <EvidenceEditor
        supportingScripts={
          <fieldset className="script-editor">
            <legend>Supporting scripts</legend>
            <p className="muted">
              Optional general analysis code for the experiment. Scripts already
              in a reproduction recipe do not need to be repeated here. Up to 10
              files and 200 KB total.
            </p>
            {scripts.map((script, index) => (
              <div className="script-fields" key={index}>
                <label>
                  Script filename {index + 1}
                  <input
                    required
                    maxLength={120}
                    value={script.name}
                    placeholder="analysis.py"
                    onChange={(event) =>
                      setScripts(
                        scripts.map((item, i) =>
                          i === index
                            ? { ...item, name: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                </label>
                <label>
                  Script content {index + 1}
                  <textarea
                    aria-label={`Script content ${index + 1}`}
                    required
                    maxLength={100000}
                    className="code-input"
                    value={script.content}
                    spellCheck={false}
                    onChange={(event) =>
                      setScripts(
                        scripts.map((item, i) =>
                          i === index
                            ? { ...item, content: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                </label>
                <button
                  type="button"
                  onClick={() =>
                    setScripts(scripts.filter((_, i) => i !== index))
                  }
                >
                  <X size={14} />
                  Remove script {index + 1}
                </button>
              </div>
            ))}
            <button
              type="button"
              disabled={scripts.length >= 10}
              onClick={() =>
                setScripts([...scripts, { name: "", content: "" }])
              }
            >
              <Plus size={14} />
              Add supporting script
            </button>
          </fieldset>
        }
        registerReading={(delta) => setReadingFiles((n) => n + delta)}
        evidence={evidence}
        setEvidence={(update) => {
          setDiff(null);
          setEvidence(update);
        }}
        uploads={uploads}
        paperId={paperId}
        registerFile={async (file) => {
          setReadingFiles((n) => n + 1);
          try {
            const { asset, upload } = await readEvidenceFile(file);
            setUploads((old) => ({ ...old, [upload.sha256]: upload }));
            return asset;
          } finally {
            setReadingFiles((n) => n - 1);
          }
        }}
      />
      {!staging && (
        <label>
          Commit comment
          <input
            name="note"
            required
            maxLength={1000}
            defaultValue={
              experiment
                ? "Updated experiment evidence"
                : "Added evidence for review"
            }
          />
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="experiment-save-actions">
        <button
          type="button"
          disabled={busy || !!readingFiles}
          onClick={() => {
            if (diff) {
              setDiff(null);
              return;
            }
            try {
              if (!formRef.current) return;
              const current = draft(new FormData(formRef.current));
              setError("");
              setDiff(
                sourceDiff(
                  {
                    title: "Experiment changes",
                    format: "markdown",
                    body: reviewText(
                      (experiment || {}) as unknown as Record<string, unknown>,
                    ),
                  },
                  {
                    title: "Experiment changes",
                    format: "markdown",
                    body: reviewText(current),
                  },
                ).slice(3),
              );
            } catch (error) {
              setError((error as Error).message);
            }
          }}
        >
          <FileDiff size={15} />
          {diff ? "Hide diff" : "View diff"}
        </button>
        <button className="primary" disabled={busy || !!readingFiles}>
          {busy
            ? "Saving…"
            : readingFiles
              ? "Reading files…"
              : staging
                ? "Save draft"
                : "Save to workspace"}
        </button>
      </div>
      <small>
        {staging
          ? "Save updates this draft. Experiments, files and paper edits are committed together when you approve and commit."
          : "Save creates one commit containing all experiment edits, figures, tables and reproduction files. Older commits retain previous figures."}
      </small>
      {diff && (
        <section
          className="source-diff experiment-diff"
          aria-label="Experiment diff"
        >
          <h3>Changes in this save</h3>
          <p>
            Green lines are additions; red lines are removals. File fingerprints
            identify the exact uploaded versions.
          </p>
          <pre>
            {diff.map((line, index) => (
              <div key={index} className={line.kind}>
                {line.kind === "added"
                  ? "+ "
                  : line.kind === "removed"
                    ? "− "
                    : "  "}
                {line.text}
              </div>
            ))}
          </pre>
        </section>
      )}
    </form>
  );
}

export function ExperimentCard({
  experiment: ex,
  tabs,
  editable,
  edit,
  discuss,
  discussion,
  remove,
  paperId,
}: {
  experiment: Experiment;
  tabs: SectionTab[];
  editable: boolean;
  edit: () => void;
  discuss: () => void;
  discussion?: React.ReactNode;
  remove?: () => void;
  paperId: string;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  useEffect(() => setExpanded(new Set()), [ex]);
  function toggle(id: string) {
    setExpanded((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }
  const supportingScripts = !!ex.scripts?.length && (
    <section className="experiment-scripts">
      <h5>Supporting scripts</h5>
      <p className="muted">General analysis code for this experiment.</p>
      {ex.scripts.map((script) => (
        <details key={script.name}>
          <summary>{script.name}</summary>
          <pre>{script.content}</pre>
        </details>
      ))}
    </section>
  );
  return (
    <article
      className="experiment card"
      data-experiment-id={ex.id}
      tabIndex={-1}
    >
      <div className="section-heading">
        <div>
          <span className="experiment-number">
            Experiment{ex.number ? " " + ex.number : ""}
          </span>
          <span className="tag">Unverified evidence</span>
          <h3>{ex.title}</h3>
          <p>{ex.question}</p>
        </div>
        <div className="editor-actions">
          {editable && (
            <button onClick={edit}>
              <Pencil size={15} />
              Edit experiment
            </button>
          )}
          <button onClick={discuss}>
            <MessageSquare size={16} />
            Discuss
          </button>
        </div>
      </div>
      {!!ex.tab_ids?.length && (
        <div className="experiment-links">
          {tabs
            .filter((tab) => ex.tab_ids?.includes(tab.id))
            .map((tab) => (
              <span className="tag" key={tab.id}>
                {tab.title}
              </span>
            ))}
        </div>
      )}
      {ex.summary && (
        <section className="experiment-narrative">
          <h4>Summary</h4>
          <p>{ex.summary}</p>
        </section>
      )}
      {(ex.evidence || supportingScripts) && (
        <EvidenceView
          evidence={ex.evidence || emptyEvidence()}
          paperId={paperId}
          expanded={expanded}
          toggle={toggle}
          supportingScripts={supportingScripts}
        />
      )}
      {ex.metrics.length > 0 ? (
        <div className="evidence-grid legacy-evidence">
          <div
            className={`evidence-grid-item ${expanded.has("legacy-chart") ? "expanded" : ""}`}
          >
            <EvidencePreview
              id="legacy-chart"
              title="Measurement comparison"
              expanded={expanded.has("legacy-chart")}
              toggle={() => toggle("legacy-chart")}
              footer={
                <small>
                  Bars show absolute magnitudes within matching metric, unit,
                  reference and aggregation.
                </small>
              }
            >
              <div className="metric-chart" aria-label="Metric comparison">
                {(expanded.has("legacy-chart")
                  ? ex.metrics
                  : ex.metrics.slice(0, 4)
                ).map((metric, index) => (
                  <div className="metric-row" key={index}>
                    <span>
                      {metric.group} · {metric.name}
                    </span>
                    <div className="bar-space">
                      <div
                        className="bar"
                        style={{
                          width: `${metric.value === null ? 0 : Math.min(100, (Math.abs(metric.value) / Math.max(...ex.metrics.filter((other) => other.name === metric.name && other.unit === metric.unit && other.reference === metric.reference && other.aggregation === metric.aggregation).map((other) => Math.abs(other.value || 0)), 0.0001)) * 100)}%`,
                        }}
                      />
                    </div>
                    <strong>
                      {metric.value === null ? "Missing" : metric.value}{" "}
                      {metric.unit}
                    </strong>
                  </div>
                ))}
              </div>
            </EvidencePreview>
          </div>
          <div
            className={`evidence-grid-item ${expanded.has("legacy-table") ? "expanded" : ""}`}
          >
            <EvidencePreview
              id="legacy-table"
              title="Measurements"
              expanded={expanded.has("legacy-table")}
              toggle={() => toggle("legacy-table")}
              footer={
                <small>
                  {ex.metrics.length} measurement rows. Edit through the
                  structured measurements field.
                </small>
              }
            >
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Metric / group",
                        "Value",
                        "Reference",
                        "Aggregation",
                        "Run",
                      ].map((heading) => (
                        <th key={heading}>{heading}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(expanded.has("legacy-table")
                      ? ex.metrics
                      : ex.metrics.slice(0, 4)
                    ).map((metric, index) => (
                      <tr key={index}>
                        <td>
                          {metric.name}
                          <small>{metric.group}</small>
                        </td>
                        <td>
                          {metric.value === null ? "Missing" : metric.value}{" "}
                          {metric.unit}
                        </td>
                        <td>{metric.reference}</td>
                        <td>{metric.aggregation}</td>
                        <td>
                          <code>{metric.run_id}</code>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </EvidencePreview>
          </div>
        </div>
      ) : !ex.evidence?.subsections.some(
          (section) => section.charts.length || section.tables?.length,
        ) ? (
        <p className="muted">
          Narrative evidence · no numeric measurements recorded.
        </p>
      ) : null}
      {ex.conclusions && (
        <section className="experiment-narrative">
          <h4>Conclusions</h4>
          <p>{ex.conclusions}</p>
        </section>
      )}
      {remove && <button onClick={remove}>Delete experiment</button>}
      {discussion}
    </article>
  );
}
