import React, { useState } from "react";
import { MessageSquare, Pencil, Plus, X } from "lucide-react";
import type { Experiment, SectionTab } from "./sections";

type Save = (
  command: Record<string, unknown>,
  note: string,
  base: string,
) => Promise<void>;

export function TabForm({
  tab,
  base,
  save,
  close,
}: {
  tab?: SectionTab;
  base: string;
  save: Save;
  close: () => void;
}) {
  const [pinnedBase] = useState(base);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <form
      className="editor-form"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setBusy(true);
        setError("");
        try {
          await save(
            {
              type: "tab",
              ...(tab ? { id: tab.id } : {}),
              title: form.get("title"),
              description: form.get("description"),
            },
            String(form.get("note")),
            pinnedBase,
          );
          close();
        } catch (error) {
          setError((error as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        Tab title
        <input
          name="title"
          required
          maxLength={80}
          defaultValue={tab?.title}
          placeholder="e.g. Methods or Results"
        />
      </label>
      <label>
        Section description
        <textarea
          name="description"
          aria-label="Section description"
          maxLength={10000}
          defaultValue={tab?.description}
          placeholder="Describe the questions and evidence organized here."
        />
      </label>
      <label>
        Commit comment
        <input
          name="note"
          required
          maxLength={1000}
          defaultValue={tab ? "Updated section tab" : "Created section tab"}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {busy ? "Saving…" : "Save tab"}
      </button>
      <small>
        Tab details and order are part of the selected branch’s history.
      </small>
    </form>
  );
}

export function ExperimentForm({
  experiment,
  tabs,
  initialTab,
  base,
  save,
  close,
}: {
  experiment?: Experiment;
  tabs: SectionTab[];
  initialTab?: string;
  base: string;
  save: Save;
  close: () => void;
}) {
  const [pinnedBase] = useState(base);
  const [scripts, setScripts] = useState(experiment?.scripts || []);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <form
      className="editor-form"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setError("");
        setBusy(true);
        try {
          let metrics;
          try {
            metrics = JSON.parse(String(form.get("metrics") || "[]"));
          } catch {
            throw new Error("Measurements must be a valid JSON array.");
          }
          await save(
            {
              type: "experiment",
              ...(experiment ? { id: experiment.id } : {}),
              title: form.get("title"),
              question: form.get("question"),
              summary: form.get("summary"),
              conclusions: form.get("conclusions"),
              metrics,
              scripts,
              tab_ids: form.getAll("tab_ids"),
            },
            String(form.get("note")),
            pinnedBase,
          );
          close();
        } catch (error) {
          setError((error as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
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
          <legend>Section tabs</legend>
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
      <fieldset className="script-editor">
        <legend>Supporting scripts</legend>
        <p className="muted">
          Retain the actual code used for these results. Up to 10 files and 200
          KB total.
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
              onClick={() => setScripts(scripts.filter((_, i) => i !== index))}
            >
              <X size={14} />
              Remove script {index + 1}
            </button>
          </div>
        ))}
        <button
          type="button"
          disabled={scripts.length >= 10}
          onClick={() => setScripts([...scripts, { name: "", content: "" }])}
        >
          <Plus size={14} />
          Add supporting script
        </button>
      </fieldset>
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
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {busy ? "Saving…" : "Save to workspace"}
      </button>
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
}: {
  experiment: Experiment;
  tabs: SectionTab[];
  editable: boolean;
  edit: () => void;
  discuss: () => void;
  discussion?: React.ReactNode;
  remove?: () => void;
}) {
  return (
    <article className="experiment card" data-experiment-id={ex.id}>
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
      {ex.metrics.length > 0 ? (
        <>
          <div className="metric-chart" aria-label="Metric comparison">
            {ex.metrics.map((metric, index) => (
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
          <small>
            Bars show absolute magnitudes, scaled within matching metric, unit,
            reference, and aggregation. Signed values appear in the table.
          </small>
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
                {ex.metrics.map((metric, index) => (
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
        </>
      ) : (
        <p className="muted">
          Narrative evidence · no numeric measurements recorded.
        </p>
      )}
      {ex.conclusions && (
        <section className="experiment-narrative">
          <h4>Conclusions</h4>
          <p>{ex.conclusions}</p>
        </section>
      )}
      {!!ex.scripts?.length && (
        <section className="experiment-scripts">
          <h4>Supporting scripts</h4>
          {ex.scripts.map((script) => (
            <details key={script.name}>
              <summary>{script.name}</summary>
              <pre>{script.content}</pre>
            </details>
          ))}
        </section>
      )}
      {remove && <button onClick={remove}>Delete experiment</button>}
      {discussion}
    </article>
  );
}
