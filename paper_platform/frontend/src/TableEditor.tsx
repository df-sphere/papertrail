import React, { useState } from "react";
import { ArrowUp, ArrowDown, Plus, X } from "lucide-react";
import {
  parseCSV,
  tableStatus,
  downloadCSV,
  type EvidenceTable,
} from "./tables";
import type { Reproduction } from "./evidence";

export function TableEditor({
  table,
  onChange,
  recipes,
  registerReading,
}: {
  table: EvidenceTable;
  onChange: (table: EvidenceTable) => void;
  recipes: Record<string, Reproduction>;
  registerReading: (delta: number) => void;
}) {
  const [error, setError] = useState("");
  const [reading, setReading] = useState(false);
  function moveRow(index: number, direction: number) {
    const rows = [...table.rows];
    [rows[index], rows[index + direction]] = [
      rows[index + direction],
      rows[index],
    ];
    onChange({ ...table, rows });
  }
  return (
    <div className="native-table-editor">
      <label>
        Table title
        <input
          aria-label="Table title"
          value={table.title}
          maxLength={240}
          onChange={(e) => onChange({ ...table, title: e.target.value })}
        />
      </label>
      <label>
        Table explanation
        <textarea
          aria-label="Table explanation"
          value={table.explanation}
          maxLength={10000}
          onChange={(e) => onChange({ ...table, explanation: e.target.value })}
        />
      </label>
      <label>
        Import or replace CSV
        <input
          type="file"
          aria-label="Import or replace CSV"
          accept=".csv,text/csv"
          disabled={reading}
          onChange={async (event) => {
            const input = event.currentTarget,
              file = input.files?.[0];
            if (!file) return;
            setError("");
            setReading(true);
            registerReading(1);
            try {
              if (file.size > 128000)
                throw Error("Table CSV imports are limited to 128 KB.");
              if (!/^[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}$/.test(file.name))
                throw Error(
                  "Use a simple CSV filename without spaces or folders.",
                );
              const csv = new TextDecoder("utf-8", { fatal: true }).decode(
                await file.arrayBuffer(),
              );
              const parsed = parseCSV(csv);
              onChange({
                ...table,
                ...parsed,
                source: {
                  name: file.name,
                  csv,
                  kind: table.source?.kind || "imported",
                },
              });
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setReading(false);
              registerReading(-1);
              input.value = "";
            }
          }}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <p className="muted">
        First row: column names. Up to 200 rows, 20 columns and 128 KB. Values
        are literal text; formulas are not evaluated.
      </p>
      <fieldset disabled={reading}>
        <legend>Table data</legend>
        <div className="table-scroll table-edit-grid">
          <table>
            <thead>
              <tr>
                <th>Row</th>
                {table.columns.map((column, index) => (
                  <th key={index}>
                    <input
                      aria-label={`Column ${index + 1} name`}
                      value={column.name}
                      maxLength={120}
                      onChange={(e) =>
                        onChange({
                          ...table,
                          columns: table.columns.map((c, i) =>
                            i === index ? { ...c, name: e.target.value } : c,
                          ),
                        })
                      }
                    />
                    <input
                      aria-label={`Column ${index + 1} unit`}
                      placeholder="Unit (optional)"
                      value={column.unit}
                      maxLength={80}
                      onChange={(e) =>
                        onChange({
                          ...table,
                          columns: table.columns.map((c, i) =>
                            i === index ? { ...c, unit: e.target.value } : c,
                          ),
                        })
                      }
                    />
                    <button
                      type="button"
                      aria-label={`Remove column ${index + 1}`}
                      disabled={table.columns.length === 1}
                      onClick={() =>
                        onChange({
                          ...table,
                          columns: table.columns.filter((_, i) => i !== index),
                          rows: table.rows.map((row) =>
                            row.filter((_, i) => i !== index),
                          ),
                        })
                      }
                    >
                      <X size={12} /> Remove column
                    </button>
                  </th>
                ))}
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, index) => (
                <tr key={index}>
                  <th>{index + 1}</th>
                  {row.map((cell, col) => (
                    <td key={col}>
                      <input
                        aria-label={`Row ${index + 1} column ${col + 1}`}
                        value={cell}
                        maxLength={2000}
                        onChange={(e) =>
                          onChange({
                            ...table,
                            rows: table.rows.map((r, i) =>
                              i === index
                                ? r.map((v, j) =>
                                    j === col ? e.target.value : v,
                                  )
                                : r,
                            ),
                          })
                        }
                      />
                    </td>
                  ))}
                  <td>
                    <div className="editor-actions">
                      <button
                        type="button"
                        aria-label={`Move row ${index + 1} up`}
                        disabled={!index}
                        onClick={() => moveRow(index, -1)}
                      >
                        <ArrowUp size={13} />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move row ${index + 1} down`}
                        disabled={index === table.rows.length - 1}
                        onClick={() => moveRow(index, 1)}
                      >
                        <ArrowDown size={13} />
                      </button>
                      <button
                        type="button"
                        aria-label={`Remove row ${index + 1}`}
                        disabled={table.rows.length === 1}
                        onClick={() =>
                          onChange({
                            ...table,
                            rows: table.rows.filter((_, i) => i !== index),
                          })
                        }
                      >
                        <X size={13} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="editor-actions">
          <button
            type="button"
            disabled={table.rows.length >= 200}
            onClick={() =>
              onChange({
                ...table,
                rows: [...table.rows, table.columns.map(() => "")],
              })
            }
          >
            <Plus size={14} /> Add row
          </button>
          <button
            type="button"
            disabled={table.columns.length >= 20}
            onClick={() =>
              onChange({
                ...table,
                columns: [
                  ...table.columns,
                  { name: `Column ${table.columns.length + 1}`, unit: "" },
                ],
                rows: table.rows.map((row) => [...row, ""]),
              })
            }
          >
            <Plus size={14} /> Add column
          </button>
          <button type="button" onClick={() => downloadCSV(table)}>
            Download table CSV
          </button>
        </div>
      </fieldset>
      <p className="table-origin">{tableStatus(table)}</p>
      {table.source && (
        <>
          <label>
            Imported data type
            <select
              aria-label="Imported data type"
              value={table.source.kind}
              onChange={(e) =>
                onChange({
                  ...table,
                  source: {
                    ...table.source!,
                    kind: e.target.value as "imported" | "generated",
                  },
                })
              }
            >
              <option value="imported">Data supplied as CSV</option>
              <option value="generated">Output generated by a script</option>
            </select>
          </label>
          <small>
            Original import: {table.source.name}. Editing cells retains the
            original and labels the changes. Reimport regenerated output to
            establish a new baseline.
          </small>
          <button type="button" onClick={() => downloadCSV(table, true)}>
            Download original CSV
          </button>
        </>
      )}
      <label>
        Table reproduction recipe
        <select
          aria-label="Table reproduction recipe"
          value={table.reproduction_id}
          onChange={(e) =>
            onChange({ ...table, reproduction_id: e.target.value })
          }
        >
          <option value="">None — manually entered or supplied data</option>
          {Object.entries(recipes).map(([id, recipe]) => (
            <option key={id} value={id}>
              {recipe.title || "Untitled recipe"}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function TableGrid({
  table,
  compact = false,
}: {
  table: EvidenceTable;
  compact?: boolean;
}) {
  const columns = compact ? table.columns.slice(0, 4) : table.columns;
  const rows = compact ? table.rows.slice(0, 4) : table.rows;
  return (
    <div className="table-scroll native-table">
      <table aria-label={table.title}>
        <thead>
          <tr>
            {columns.map((c, i) => (
              <th key={i}>
                {c.name}
                {c.unit && <small>{c.unit}</small>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((_, j) => (
                <td key={j}>
                  {row[j] === "" ? <span className="muted">—</span> : row[j]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
