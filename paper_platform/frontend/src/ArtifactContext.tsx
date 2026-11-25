import { createContext, useContext } from "react";
import { evidenceUrl, type EvidenceFile } from "./evidence";

export const ArtifactContext = createContext<{
  base: string;
  revision: number;
} | null>(null);
export function useEvidenceUrl() {
  const context = useContext(ArtifactContext);
  return (paperId: string, file: EvidenceFile, download = false) =>
    context
      ? `${context.base}${encodeURIComponent(file.sha256)}/?revision=${context.revision}&name=${encodeURIComponent(file.name)}${download ? "&download=1" : ""}`
      : evidenceUrl(paperId, file, download);
}
