export type TableColumn = { name: string; unit: string };
export type TableData = { columns: TableColumn[]; rows: string[][] };
export type EvidenceTable = TableData & {
  id: string;
  title: string;
  explanation: string;
  reproduction_id: string;
  source: { name: string; csv: string; kind: "imported" | "generated" } | null;
};

export function tableValidation(table: TableData): string | null {
  if (!table.columns.length || table.columns.length > 20)
    return "A table needs 1–20 columns.";
  if (
    table.columns.some(
      (c) =>
        !c.name.trim() ||
        c.name.trim().length > 120 ||
        c.unit.length > 80 ||
        /\0/.test(c.name + c.unit),
    )
  )
    return "Give every column a name (up to 120 characters) and an optional unit (up to 80).";
  if (
    new Set(table.columns.map((c) => c.name.trim())).size !==
    table.columns.length
  )
    return "Table column names must be distinct.";
  if (!table.rows.length || table.rows.length > 200)
    return "A table needs 1–200 data rows.";
  if (
    table.rows.some(
      (row) =>
        row.length !== table.columns.length ||
        row.some((cell) => cell.length > 2000 || cell.includes("\0")),
    )
  )
    return "Rows must match the columns; each cell is limited to 2,000 characters.";
  return null;
}

// CSV values remain literal strings, preserving precision, missing cells and identifiers.
export function parseCSV(text: string): TableData {
  if (new TextEncoder().encode(text).length > 128000)
    throw Error("Table CSV imports are limited to 128 KB.");
  text = text.replace(/^\uFEFF/, "");
  const records: string[][] = [];
  let row: string[] = [],
    field = "",
    quoted = false,
    closed = false,
    touched = false;
  function finishRow() {
    if (touched || row.length || field.length) row.push(field);
    records.push(row);
    row = [];
    field = "";
    closed = false;
    touched = false;
  }
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (char === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          quoted = false;
          closed = true;
        }
      } else field += char;
    } else if (char === ",") {
      row.push(field);
      field = "";
      closed = false;
      touched = true;
    } else if (char === "\r" || char === "\n") {
      if (char === "\r" && text[i + 1] === "\n") i++;
      finishRow();
    } else {
      if (closed) throw Error("Invalid CSV quoting.");
      if (char === '"' && !field && !touched) quoted = true;
      else field += char;
      touched = true;
    }
    // A delimiter starts a new field, which may be quoted.
    if (!quoted && char === ",") touched = false;
  }
  if (quoted) throw Error("CSV contains an unclosed quoted cell.");
  if (touched || row.length || field.length || closed) finishRow();
  if (records.length < 2)
    throw Error("CSV needs a header and at least one data row.");
  const data = {
    columns: records[0].map((name) => ({ name: name.trim(), unit: "" })),
    rows: records.slice(1),
  };
  const error = tableValidation(data);
  if (error) throw Error(error);
  return data;
}

export function toCSV(table: TableData): string {
  const escape = (value: string) =>
    value === "" || /[",\r\n]/.test(value)
      ? '"' + value.replace(/"/g, '""') + '"'
      : value;
  return (
    [table.columns.map((c) => c.name), ...table.rows]
      .map((row) => row.map(escape).join(","))
      .join("\r\n") + "\r\n"
  );
}

export function tableStatus(table: EvidenceTable): string {
  if (!table.source) return "Manually entered";
  try {
    const original = parseCSV(table.source.csv);
    if (
      JSON.stringify(original.rows) !== JSON.stringify(table.rows) ||
      JSON.stringify(original.columns.map((c) => c.name)) !==
        JSON.stringify(table.columns.map((c) => c.name.trim()))
    )
      return "Manually modified since CSV import";
  } catch {
    return "Import source unavailable";
  }
  return table.source.kind === "generated"
    ? "Imported generated output · unverified"
    : "Imported CSV";
}

export function emptyTable(): EvidenceTable {
  return {
    id: crypto.randomUUID(),
    title: "",
    explanation: "",
    columns: [
      { name: "Label", unit: "" },
      { name: "Value", unit: "" },
    ],
    rows: [["", ""]],
    source: null,
    reproduction_id: "",
  };
}

export function downloadCSV(table: EvidenceTable, original = false) {
  const blob = new Blob(
    [original && table.source ? table.source.csv : toCSV(table)],
    { type: "text/csv;charset=utf-8" },
  );
  const url = URL.createObjectURL(blob),
    link = document.createElement("a");
  link.href = url;
  link.download =
    original && table.source
      ? table.source.name
      : `${table.title.replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 80) || "table"}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
