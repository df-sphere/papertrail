export function previewStatus({
  compiling,
  current,
  rendered,
  failed,
  hasPdf,
}: {
  compiling: boolean;
  current: string;
  rendered: string;
  failed: string;
  hasPdf: boolean;
}) {
  // A failed retry must not leave an earlier successful render labeled current.
  if (compiling) return "Compiling current draft…";
  if (failed && failed === current)
    return "Compilation failed · preview not updated";
  if (rendered === current) return "Matches this draft";
  if (hasPdf) return "Preview needs updating";
  return "Published PDF · draft not compiled";
}
