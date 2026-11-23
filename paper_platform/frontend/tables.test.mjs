import assert from "node:assert/strict";
import test from "node:test";
import { parseCSV, toCSV, tableStatus, tableValidation } from "./src/tables.ts";

test("CSV preserves quoted text, unicode, empty cells, identifiers and numeric precision", () => {
  const csv =
    '\ufeffID,Description,Value\r\n001,"α, β",0.123456789012345678\r\n002,"line one\nline ""two""",\r\n';
  const data = parseCSV(csv);
  assert.deepEqual(data.rows, [
    ["001", "α, β", "0.123456789012345678"],
    ["002", 'line one\nline "two"', ""],
  ]);
  assert.deepEqual(parseCSV(toCSV(data)), data);
  assert.equal(parseCSV('A,B\n"",x\n').rows[0][0], "");
  assert.equal(parseCSV("A,B\n1,\n").rows[0][1], "");
});
test("Malformed and oversized CSV imports fail without truncating values", () => {
  for (const csv of [
    "",
    "a,b",
    "a,a\n1,2\n",
    "a,b\n1\n",
    'a\n"unclosed',
    'a\n"value"bad\n',
    "a\n\0\n",
    "a\n" + "x".repeat(2001),
    "a\n" + "1\n".repeat(201),
    "a\n" + "α".repeat(64001),
  ])
    assert.throws(() => parseCSV(csv));
});
test("CSV export retains empty rows in a one-column table", () => {
  const data = {
    columns: [{ name: "Observation", unit: "" }],
    rows: [[""], ["present"], [""]],
  };
  assert.deepEqual(parseCSV(toCSV(data)), data);
});
test("Manual changes are distinguished from imported generated output and reverting restores status", () => {
  const source = {
    name: "result.csv",
    kind: "generated",
    csv: "Model,Loss\nTrial,0.34\n",
  };
  const table = { ...parseCSV(source.csv), source };
  assert.equal(tableStatus(table), "Imported generated output · unverified");
  const edited = { ...table, rows: [["Trial", "0.30"]] };
  assert.equal(tableStatus(edited), "Manually modified since CSV import");
  assert.equal(edited.source.csv, source.csv);
  assert.equal(tableStatus({ ...table, source: null }), "Manually entered");
  assert.equal(
    tableStatus({ ...table, source: { ...source, kind: "imported" } }),
    "Imported CSV",
  );
  assert.equal(
    tableStatus({
      ...table,
      columns: [
        { name: "Model", unit: "" },
        { name: "Error", unit: "" },
      ],
    }),
    "Manually modified since CSV import",
  );
});
test("Tables validate shape and names while literal strings are never converted to formulas", () => {
  const data = parseCSV("ID,Text\n001,=1+2\n");
  assert.equal(data.rows[0][1], "=1+2");
  assert.equal(tableValidation(data), null);
  assert.match(tableValidation({ ...data, rows: [] }), /rows/);
  assert.match(
    tableValidation({
      ...data,
      columns: [
        { name: "ID", unit: "" },
        { name: " ID ", unit: "" },
      ],
    }),
    /distinct/,
  );
});
