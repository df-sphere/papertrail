import { tableValidation, type EvidenceTable } from "./tables.ts";
export type EvidenceFile = {
  sha256: string;
  name: string;
  media_type: string;
  size: number;
};
export type EvidenceUpload = { sha256: string; content_base64: string };
export type Reproduction = {
  title: string;
  command: string;
  environment: string;
  parameters: string;
  files: (EvidenceFile & { role: "script" | "input" })[];
  references: { location: string; sha256: string; description: string }[];
};
export type EvidenceChart = {
  id: string;
  title: string;
  explanation: string;
  figure: EvidenceFile | null;
  reproduction_id: string;
};
export type Subsection = {
  id: string;
  title: string;
  explanation: string;
  charts: EvidenceChart[];
  tables?: EvidenceTable[];
};
export type Evidence = {
  subsections: Subsection[];
  reproductions: Record<string, Reproduction>;
};

export const emptyEvidence = (): Evidence => ({
  subsections: [],
  reproductions: {},
});
export const emptyReproduction = (): Reproduction => ({
  title: "",
  command: "",
  environment: "",
  parameters: "",
  files: [],
  references: [],
});

export function moveItem<T>(items: T[], index: number, direction: -1 | 1): T[] {
  const result = [...items],
    next = index + direction;
  if (index < 0 || next < 0 || next >= items.length) return result;
  [result[index], result[next]] = [result[next], result[index]];
  return result;
}

export function evidenceFiles(evidence: Evidence): EvidenceFile[] {
  return [
    ...evidence.subsections.flatMap((s) =>
      s.charts.flatMap((c) => (c.figure ? [c.figure] : [])),
    ),
    ...Object.values(evidence.reproductions).flatMap((r) => r.files),
  ];
}

export function pendingUploads(
  evidence: Evidence,
  uploads: Record<string, EvidenceUpload>,
): EvidenceUpload[] {
  const used = new Set(evidenceFiles(evidence).map((file) => file.sha256));
  const selected = Object.values(uploads).filter((upload) =>
    used.has(upload.sha256),
  );
  const sizes = new Map(
    evidenceFiles(evidence).map((file) => [file.sha256, file.size]),
  );
  if (
    selected.reduce((total, file) => total + (sizes.get(file.sha256) || 0), 0) >
    8 * 1024 * 1024
  )
    throw new Error("Upload at most 8 MB of new evidence files per save.");
  return selected;
}

export function evidenceValidation(evidence: Evidence): string | null {
  for (const section of evidence.subsections) {
    if (!section.title.trim()) return "Give each subsection a title.";
    for (const chart of section.charts) {
      if (!chart.title.trim()) return "Give each chart a title.";
      if (!chart.figure) return `Attach the figure for “${chart.title}”.`;
      if (
        !["image/png", "image/jpeg", "application/pdf"].includes(
          chart.figure.media_type,
        )
      )
        return "Charts must be PNG, JPEG or PDF files.";
      if (!evidence.reproductions[chart.reproduction_id])
        return `Choose a reproduction recipe for “${chart.title}”.`;
    }
    for (const table of section.tables || []) {
      if (!table.title.trim()) return "Give each table a title.";
      const error = tableValidation(table);
      if (error) return error;
      if (
        (table.reproduction_id &&
          !evidence.reproductions[table.reproduction_id]) ||
        (table.source?.kind === "generated" && !table.reproduction_id)
      )
        return "Choose a reproduction recipe for generated tables.";
    }
  }
  for (const recipe of Object.values(evidence.reproductions)) {
    if (
      !recipe.title.trim() ||
      !recipe.command.trim() ||
      !recipe.environment.trim()
    )
      return "Each reproduction recipe needs a title, run command and dependency versions.";
    if (!recipe.files.some((file) => file.role === "script"))
      return `Attach the producing script for “${recipe.title}”.`;
    if (
      !recipe.files.some((file) => file.role === "input") &&
      !recipe.references.length
    )
      return `Attach input data or an external input reference for “${recipe.title}”.`;
    if (
      new Set(recipe.files.map((file) => file.name)).size !==
      recipe.files.length
    )
      return `Use distinct filenames within “${recipe.title}”.`;
    for (const reference of recipe.references)
      if (
        !reference.location.trim() ||
        !reference.description.trim() ||
        !/^[a-f0-9]{64}$/.test(reference.sha256)
      )
        return "External inputs need a location, description and 64-character SHA-256 checksum.";
  }
  return null;
}

export async function readEvidenceFile(
  file: File,
): Promise<{ asset: EvidenceFile; upload: EvidenceUpload }> {
  if (!/^[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}$/.test(file.name))
    throw new Error(
      "Rename the file using letters, numbers, dots, dashes or underscores, without spaces or folders.",
    );
  if (!file.size || file.size > 4 * 1024 * 1024)
    throw new Error("Evidence files must be nonempty and at most 4 MB each.");
  const buffer = await file.arrayBuffer(),
    bytes = new Uint8Array(buffer);
  const sha256 = Array.from(
    new Uint8Array(await crypto.subtle.digest("SHA-256", buffer)),
    (byte) => byte.toString(16).padStart(2, "0"),
  ).join("");
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 32768)
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 32768));
  const media_type =
    bytes[0] === 0x89 && bytes[1] === 0x50
      ? "image/png"
      : bytes[0] === 0xff && bytes[1] === 0xd8
        ? "image/jpeg"
        : binary.startsWith("%PDF-")
          ? "application/pdf"
          : "application/octet-stream";
  return {
    asset: { sha256, name: file.name, size: file.size, media_type },
    upload: { sha256, content_base64: btoa(binary) },
  };
}

export function evidenceUrl(
  paperId: string,
  file: EvidenceFile,
  download = false,
) {
  return `/api/papers/${encodeURIComponent(paperId)}/artifacts/${encodeURIComponent(file.sha256)}/?name=${encodeURIComponent(file.name)}${download ? "&download=1" : ""}`;
}
