import { useEvidenceUrl } from "./ArtifactContext";
import React, { useState } from "react";
import { ArrowDown, ArrowUp, Download, Pencil, Plus, X } from "lucide-react";
import { ChartFigure } from "./ChartFigure";
import { TableEditor, TableGrid } from "./TableEditor";
import { emptyTable, tableStatus, downloadCSV } from "./tables";
import { EvidencePreview } from "./EvidencePreview";
import {
  emptyReproduction,
  moveItem,
  type Evidence,
  type EvidenceFile,
  type EvidenceUpload,
  type Reproduction,
  type Subsection,
  type EvidenceChart,
} from "./evidence";

type RegisterFile = (file: File) => Promise<EvidenceFile>;

function FilePicker({
  label,
  accept,
  multiple,
  onFiles,
}: {
  label: string;
  accept?: string;
  multiple?: boolean;
  onFiles: (files: File[]) => Promise<void>;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <div className="evidence-file-picker">
      <label>
        {label}
        <input
          type="file"
          aria-label={label}
          accept={accept}
          multiple={multiple}
          disabled={busy}
          onChange={async (event) => {
            const input = event.currentTarget,
              files = Array.from(input.files || []);
            if (!files.length) return;
            setBusy(true);
            setError("");
            try {
              await onFiles(files);
            } catch (error) {
              setError((error as Error).message);
            } finally {
              setBusy(false);
              input.value = "";
            }
          }}
        />
      </label>
      {busy && <small>Reading files…</small>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function EvidenceEditor({
  evidence,
  setEvidence,
  registerFile,
  uploads,
  paperId,
  supportingScripts,
  registerReading,
}: {
  evidence: Evidence;
  setEvidence: React.Dispatch<React.SetStateAction<Evidence>>;
  registerFile: RegisterFile;
  uploads: Record<string, EvidenceUpload>;
  paperId: string;
  supportingScripts: React.ReactNode;
  registerReading: (delta: number) => void;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  function sectionChange(
    id: string,
    change: (section: Subsection) => Subsection,
  ) {
    setEvidence((old) => ({
      ...old,
      subsections: old.subsections.map((s) => (s.id === id ? change(s) : s)),
    }));
  }
  function chartChange(
    section: string,
    id: string,
    changes: Partial<EvidenceChart>,
  ) {
    sectionChange(section, (s) => ({
      ...s,
      charts: s.charts.map((c) => (c.id === id ? { ...c, ...changes } : c)),
    }));
  }
  function recipeChange(
    id: string,
    change: (recipe: Reproduction) => Reproduction,
  ) {
    setEvidence((old) =>
      old.reproductions[id]
        ? {
            ...old,
            reproductions: {
              ...old.reproductions,
              [id]: change(old.reproductions[id]),
            },
          }
        : old,
    );
  }
  return (
    <section className="evidence-editor" aria-label="Experiment subsections">
      <div className="section-heading">
        <div>
          <h3>Subsections, figures & tables</h3>
          <p>
            Organize the experiment into explanations, figures and editable
            tables.
          </p>
        </div>
        <button
          type="button"
          disabled={evidence.subsections.length >= 30}
          onClick={() => {
            const id = crypto.randomUUID();
            setEvidence((old) => ({
              ...old,
              subsections: [
                ...old.subsections,
                { id, title: "", explanation: "", charts: [] },
              ],
            }));
            setEditing(id);
          }}
        >
          <Plus size={15} />
          Add subsection
        </button>
      </div>
      {!evidence.subsections.length && (
        <p className="muted">
          Add a subsection for your method, results, or a group of related
          charts. Text-only subsections are welcome.
        </p>
      )}
      {evidence.subsections.map((section, sectionIndex) => (
        <section
          className="subsection-editor"
          key={section.id}
          data-subsection-id={section.id}
        >
          <div className="section-heading">
            <h4>
              {sectionIndex + 1}. {section.title || "Untitled subsection"}
            </h4>
            <div className="editor-actions">
              <button
                type="button"
                aria-label="Move subsection up"
                disabled={!sectionIndex}
                onClick={() =>
                  setEvidence((old) => ({
                    ...old,
                    subsections: moveItem(old.subsections, sectionIndex, -1),
                  }))
                }
              >
                <ArrowUp size={14} />
              </button>
              <button
                type="button"
                aria-label="Move subsection down"
                disabled={sectionIndex === evidence.subsections.length - 1}
                onClick={() =>
                  setEvidence((old) => ({
                    ...old,
                    subsections: moveItem(old.subsections, sectionIndex, 1),
                  }))
                }
              >
                <ArrowDown size={14} />
              </button>
              <button
                type="button"
                onClick={() =>
                  setEditing(editing === section.id ? null : section.id)
                }
              >
                <Pencil size={14} />
                {editing === section.id
                  ? "Done editing subsection"
                  : "Edit subsection"}
              </button>
              <button
                type="button"
                aria-label="Remove subsection"
                onClick={() =>
                  setEvidence((old) => ({
                    ...old,
                    subsections: old.subsections.filter(
                      (s) => s.id !== section.id,
                    ),
                  }))
                }
              >
                <X size={14} />
              </button>
            </div>
          </div>
          {editing !== section.id ? (
            <p className="muted">
              {section.charts.length} chart
              {section.charts.length === 1 ? "" : "s"} ·{" "}
              {section.tables?.length || 0} tables ·{" "}
              {section.explanation || "No explanation yet"}
            </p>
          ) : (
            <>
              <label>
                Subsection title
                <input
                  aria-label="Subsection title"
                  value={section.title}
                  maxLength={160}
                  onChange={(event) =>
                    sectionChange(section.id, (s) => ({
                      ...s,
                      title: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                Subsection explanation
                <textarea
                  aria-label="Subsection explanation"
                  value={section.explanation}
                  maxLength={10000}
                  onChange={(event) =>
                    sectionChange(section.id, (s) => ({
                      ...s,
                      explanation: event.target.value,
                    }))
                  }
                />
              </label>
              {section.charts.map((chart, chartIndex) => (
                <fieldset className="chart-editor" key={chart.id}>
                  <legend>Chart {chartIndex + 1}</legend>
                  <div className="editor-actions">
                    <button
                      type="button"
                      aria-label="Move chart up"
                      disabled={!chartIndex}
                      onClick={() =>
                        sectionChange(section.id, (s) => ({
                          ...s,
                          charts: moveItem(s.charts, chartIndex, -1),
                        }))
                      }
                    >
                      <ArrowUp size={14} />
                    </button>
                    <button
                      type="button"
                      aria-label="Move chart down"
                      disabled={chartIndex === section.charts.length - 1}
                      onClick={() =>
                        sectionChange(section.id, (s) => ({
                          ...s,
                          charts: moveItem(s.charts, chartIndex, 1),
                        }))
                      }
                    >
                      <ArrowDown size={14} />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        sectionChange(section.id, (s) => ({
                          ...s,
                          charts: s.charts.filter((c) => c.id !== chart.id),
                        }))
                      }
                    >
                      <X size={14} />
                      Remove chart
                    </button>
                  </div>
                  <label>
                    Chart title
                    <input
                      aria-label="Chart title"
                      value={chart.title}
                      maxLength={240}
                      onChange={(event) =>
                        chartChange(section.id, chart.id, {
                          title: event.target.value,
                        })
                      }
                    />
                  </label>
                  <label>
                    Chart explanation
                    <textarea
                      aria-label="Chart explanation"
                      value={chart.explanation}
                      maxLength={10000}
                      onChange={(event) =>
                        chartChange(section.id, chart.id, {
                          explanation: event.target.value,
                        })
                      }
                    />
                  </label>
                  {chart.figure && (
                    <>
                      <ChartFigure
                        file={chart.figure}
                        title={chart.title || "Draft chart"}
                        paperId={paperId}
                        upload={uploads[chart.figure.sha256]}
                      />
                      <small>
                        {chart.figure.name} ·{" "}
                        {(chart.figure.size / 1024).toFixed(1)} KB
                      </small>
                    </>
                  )}
                  <FilePicker
                    label={chart.figure ? "Replace figure file" : "Figure file"}
                    accept="image/png,image/jpeg,application/pdf"
                    onFiles={async (files) => {
                      const file = await registerFile(files[0]);
                      if (
                        ![
                          "image/png",
                          "image/jpeg",
                          "application/pdf",
                        ].includes(file.media_type)
                      )
                        throw new Error("Choose a PNG, JPEG or PDF chart.");
                      chartChange(section.id, chart.id, { figure: file });
                    }}
                  />
                  <label>
                    Reproduction recipe
                    <select
                      aria-label="Reproduction recipe"
                      value={chart.reproduction_id}
                      onChange={(event) =>
                        chartChange(section.id, chart.id, {
                          reproduction_id: event.target.value,
                        })
                      }
                    >
                      <option value="">Choose script and inputs</option>
                      {Object.entries(evidence.reproductions).map(
                        ([id, recipe], index) => (
                          <option key={id} value={id}>
                            {recipe.title ||
                              `Untitled reproduction recipe ${index + 1}`}
                          </option>
                        ),
                      )}
                    </select>
                  </label>
                </fieldset>
              ))}
              <button
                type="button"
                disabled={section.charts.length >= 20}
                onClick={() =>
                  setEvidence((old) => {
                    const existing = Object.keys(old.reproductions)[0],
                      recipeId = existing || crypto.randomUUID();
                    return {
                      ...old,
                      reproductions: existing
                        ? old.reproductions
                        : {
                            ...old.reproductions,
                            [recipeId]: emptyReproduction(),
                          },
                      subsections: old.subsections.map((s) =>
                        s.id !== section.id
                          ? s
                          : {
                              ...s,
                              charts: [
                                ...s.charts,
                                {
                                  id: crypto.randomUUID(),
                                  title: "",
                                  explanation: "",
                                  figure: null,
                                  reproduction_id: recipeId,
                                },
                              ],
                            },
                      ),
                    };
                  })
                }
              >
                <Plus size={14} />
                Add chart
              </button>
              {(section.tables || []).map((table, tableIndex) => (
                <fieldset
                  className="table-editor"
                  key={table.id}
                  data-table-id={table.id}
                >
                  <legend>Table {tableIndex + 1}</legend>
                  <div className="editor-actions">
                    <button
                      type="button"
                      aria-label="Move table up"
                      disabled={!tableIndex}
                      onClick={() =>
                        sectionChange(section.id, (s) => ({
                          ...s,
                          tables: moveItem(s.tables || [], tableIndex, -1),
                        }))
                      }
                    >
                      <ArrowUp size={14} />
                    </button>
                    <button
                      type="button"
                      aria-label="Move table down"
                      disabled={
                        tableIndex === (section.tables?.length || 0) - 1
                      }
                      onClick={() =>
                        sectionChange(section.id, (s) => ({
                          ...s,
                          tables: moveItem(s.tables || [], tableIndex, 1),
                        }))
                      }
                    >
                      <ArrowDown size={14} />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        sectionChange(section.id, (s) => ({
                          ...s,
                          tables: s.tables?.filter((t) => t.id !== table.id),
                        }))
                      }
                    >
                      <X size={14} /> Remove table
                    </button>
                  </div>
                  <TableEditor
                    table={table}
                    recipes={evidence.reproductions}
                    registerReading={registerReading}
                    onChange={(updated) =>
                      sectionChange(section.id, (s) => ({
                        ...s,
                        tables: s.tables?.map((t) =>
                          t.id === table.id ? updated : t,
                        ),
                      }))
                    }
                  />
                </fieldset>
              ))}
              <button
                type="button"
                disabled={(section.tables?.length || 0) >= 10}
                onClick={() =>
                  sectionChange(section.id, (s) => ({
                    ...s,
                    tables: [...(s.tables || []), emptyTable()],
                  }))
                }
              >
                <Plus size={14} /> Add table
              </button>
              <small>
                Changes stay in this draft until you save the experiment.
              </small>
            </>
          )}
        </section>
      ))}
      <section className="scripts-inputs" aria-label="Scripts and inputs">
        <h3>Scripts & inputs</h3>
        <p className="muted">
          Attach general analysis code below, or link a reproduction recipe to
          particular figures and tables. You only need to supply each script
          once.
        </p>
        {supportingScripts}
        <div className="section-heading">
          <div>
            <h4>Reproduction recipes</h4>
            <p>
              Each chart and imported generated table needs its producing script
              and inputs. Several outputs can share a recipe.
            </p>
          </div>
          <button
            type="button"
            disabled={Object.keys(evidence.reproductions).length >= 20}
            onClick={() =>
              setEvidence((old) => ({
                ...old,
                reproductions: {
                  ...old.reproductions,
                  [crypto.randomUUID()]: emptyReproduction(),
                },
              }))
            }
          >
            <Plus size={15} />
            Add reproduction recipe
          </button>
        </div>
        {Object.entries(evidence.reproductions).map(([id, recipe], index) => {
          const linked = evidence.subsections
            .flatMap((s) => [...s.charts, ...(s.tables || [])])
            .filter((c) => c.reproduction_id === id).length;
          return (
            <fieldset className="reproduction-editor" key={id}>
              <legend>Reproduction recipe {index + 1}</legend>
              <label>
                Set title
                <input
                  aria-label="Set title"
                  value={recipe.title}
                  maxLength={160}
                  onChange={(event) =>
                    recipeChange(id, (r) => ({
                      ...r,
                      title: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                Run command
                <input
                  aria-label="Run command"
                  value={recipe.command}
                  maxLength={2000}
                  placeholder="python plot.py --input results.csv"
                  onChange={(event) =>
                    recipeChange(id, (r) => ({
                      ...r,
                      command: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                Dependency versions
                <textarea
                  aria-label="Dependency versions"
                  value={recipe.environment}
                  maxLength={3000}
                  placeholder="Python 3.13; reportlab 4.5.1"
                  onChange={(event) =>
                    recipeChange(id, (r) => ({
                      ...r,
                      environment: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                Parameters and random seeds
                <textarea
                  aria-label="Parameters and random seeds"
                  value={recipe.parameters}
                  maxLength={3000}
                  onChange={(event) =>
                    recipeChange(id, (r) => ({
                      ...r,
                      parameters: event.target.value,
                    }))
                  }
                />
              </label>
              <div className="reproduction-files">
                {recipe.files.map((file, fileIndex) => (
                  <div
                    className="reproduction-file"
                    key={file.name + fileIndex}
                  >
                    <span>
                      <strong>{file.name}</strong>
                      <small>
                        {file.role} · {(file.size / 1024).toFixed(1)} KB
                      </small>
                    </span>
                    <button
                      type="button"
                      aria-label={`Remove file ${file.name}`}
                      onClick={() =>
                        recipeChange(id, (r) => ({
                          ...r,
                          files: r.files.filter((_, i) => i !== fileIndex),
                        }))
                      }
                    >
                      <X size={14} />
                    </button>
                  </div>
                ))}
              </div>
              {(["script", "input"] as const).map((role) => (
                <FilePicker
                  key={role}
                  label={
                    role === "script" ? "Producing scripts" : "Input data files"
                  }
                  multiple
                  onFiles={async (files) => {
                    const attached = await Promise.all(files.map(registerFile));
                    recipeChange(id, (r) => ({
                      ...r,
                      files: [
                        ...r.files,
                        ...attached.map((file) => ({ ...file, role })),
                      ],
                    }));
                  }}
                />
              ))}
              {recipe.references.map((reference, refIndex) => (
                <div className="external-input" key={refIndex}>
                  {(
                    [
                      ["location", "Input location"],
                      ["description", "Input description"],
                      ["sha256", "SHA-256 checksum"],
                    ] as const
                  ).map(([key, label]) => (
                    <label key={key}>
                      {label}
                      <input
                        aria-label={label}
                        value={reference[key]}
                        onChange={(event) =>
                          recipeChange(id, (r) => ({
                            ...r,
                            references: r.references.map((item, i) =>
                              i === refIndex
                                ? { ...item, [key]: event.target.value }
                                : item,
                            ),
                          }))
                        }
                      />
                    </label>
                  ))}
                  <button
                    type="button"
                    onClick={() =>
                      recipeChange(id, (r) => ({
                        ...r,
                        references: r.references.filter(
                          (_, i) => i !== refIndex,
                        ),
                      }))
                    }
                  >
                    Remove input reference
                  </button>
                </div>
              ))}
              <button
                type="button"
                onClick={() =>
                  recipeChange(id, (r) => ({
                    ...r,
                    references: [
                      ...r.references,
                      { location: "", description: "", sha256: "" },
                    ],
                  }))
                }
              >
                Add external input reference
              </button>
              <small>
                For large inputs that stay on the cluster, record the location
                and SHA-256 checksum—a fingerprint identifying the exact file.
                References are not fetched.
              </small>
              <div className="section-heading">
                <small>
                  {linked
                    ? `Used by ${linked} output${linked === 1 ? "" : "s"}`
                    : "Not currently linked to a figure or table"}
                </small>
                <button
                  type="button"
                  disabled={linked > 0}
                  title={
                    linked
                      ? "Reassign or remove its figures and tables first"
                      : undefined
                  }
                  onClick={() =>
                    setEvidence((old) => ({
                      ...old,
                      reproductions: Object.fromEntries(
                        Object.entries(old.reproductions).filter(
                          ([key]) => key !== id,
                        ),
                      ),
                    }))
                  }
                >
                  Remove reproduction recipe
                </button>
              </div>
            </fieldset>
          );
        })}
        <p className="muted">
          PNG, JPEG or PDF figures. Up to 4 MB per file and 8 MB of new files
          per save. Scripts are retained for reproduction; saving does not
          execute them.
        </p>
      </section>
    </section>
  );
}

export function EvidenceView({
  evidence,
  paperId,
  expanded,
  toggle,
  supportingScripts,
}: {
  evidence: Evidence;
  paperId: string;
  expanded: Set<string>;
  toggle: (id: string) => void;
  supportingScripts: React.ReactNode;
}) {
  const evidenceUrl = useEvidenceUrl();
  return (
    <div className="experiment-evidence">
      {evidence.subsections.map((section, index) => (
        <section
          className="experiment-subsection"
          key={section.id}
          data-subsection-id={section.id}
        >
          <div className="section-heading">
            <h4>
              {index + 1}. {section.title}
            </h4>
            <small>
              {section.charts.length} chart
              {section.charts.length === 1 ? "" : "s"}
              {` · ${section.tables?.length || 0} tables`}
            </small>
          </div>
          {section.explanation && (
            <p className="evidence-explanation">{section.explanation}</p>
          )}
          <div className="evidence-grid">
            {section.charts.map((chart) => (
              <div
                className={`evidence-grid-item ${expanded.has(chart.id) ? "expanded" : ""}`}
                key={chart.id}
                data-chart-id={chart.id}
              >
                <EvidencePreview
                  className="experiment-chart"
                  id={chart.id}
                  title={chart.title}
                  expanded={expanded.has(chart.id)}
                  toggle={() => toggle(chart.id)}
                  footer={
                    <>
                      {chart.explanation && (
                        <figcaption className="evidence-explanation">
                          {chart.explanation}
                        </figcaption>
                      )}
                      <div className="chart-links">
                        {chart.figure && (
                          <a href={evidenceUrl(paperId, chart.figure, true)}>
                            <Download size={14} /> Download figure
                          </a>
                        )}
                        <span>
                          Recipe:{" "}
                          {evidence.reproductions[chart.reproduction_id]?.title}
                        </span>
                      </div>
                    </>
                  }
                >
                  {chart.figure && (
                    <ChartFigure
                      file={chart.figure}
                      paperId={paperId}
                      title={chart.title}
                    />
                  )}
                </EvidencePreview>
              </div>
            ))}
            {(section.tables || []).map((table) => (
              <div
                className={`evidence-grid-item ${expanded.has(table.id) ? "expanded" : ""}`}
                key={table.id}
                data-table-id={table.id}
              >
                <EvidencePreview
                  id={table.id}
                  title={table.title}
                  expanded={expanded.has(table.id)}
                  toggle={() => toggle(table.id)}
                  footer={
                    <>
                      <figcaption className="evidence-explanation">
                        {table.explanation}
                      </figcaption>
                      <small>
                        {table.rows.length} rows · {table.columns.length}{" "}
                        columns · {tableStatus(table)}
                      </small>
                      <div className="chart-links">
                        <button
                          type="button"
                          onClick={() => downloadCSV(table)}
                        >
                          <Download size={14} /> Download table CSV
                        </button>
                        {table.source && (
                          <button
                            type="button"
                            onClick={() => downloadCSV(table, true)}
                          >
                            Original CSV
                          </button>
                        )}
                        {table.reproduction_id && (
                          <span>
                            Recipe:{" "}
                            {
                              evidence.reproductions[table.reproduction_id]
                                ?.title
                            }
                          </span>
                        )}
                      </div>
                    </>
                  }
                >
                  <TableGrid table={table} compact={!expanded.has(table.id)} />
                </EvidencePreview>
              </div>
            ))}
          </div>
        </section>
      ))}
      {(!!Object.keys(evidence.reproductions).length ||
        !!supportingScripts) && (
        <section className="experiment-reproductions">
          <h4>Scripts & inputs</h4>
          {supportingScripts}
          <p className="muted">
            Files supplied · reproduction not independently verified
          </p>
          {Object.entries(evidence.reproductions).map(([id, recipe]) => (
            <details key={id} className="reproduction-details">
              <summary>{recipe.title}</summary>
              <h5>Run command</h5>
              <pre>{recipe.command}</pre>
              <h5>Dependency versions</h5>
              <p className="evidence-explanation">{recipe.environment}</p>
              {recipe.parameters && (
                <>
                  <h5>Parameters and random seeds</h5>
                  <p className="evidence-explanation">{recipe.parameters}</p>
                </>
              )}
              <div className="reproduction-files">
                {recipe.files.map((file) => (
                  <a
                    className="reproduction-file"
                    key={file.name}
                    href={evidenceUrl(paperId, file, true)}
                  >
                    <Download size={14} />
                    <span>
                      <strong>{file.name}</strong>
                      <small>
                        {file.role} · {(file.size / 1024).toFixed(1)} KB
                      </small>
                    </span>
                  </a>
                ))}
              </div>
              {recipe.references.map((reference, index) => (
                <div className="external-input" key={index}>
                  <strong>{reference.description}</strong>
                  <p>{reference.location}</p>
                  <small>SHA-256 content fingerprint</small>
                  <code>{reference.sha256}</code>
                </div>
              ))}
            </details>
          ))}
        </section>
      )}
    </div>
  );
}
