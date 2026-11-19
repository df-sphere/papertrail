export type ComparisonCommit = {
  id: string;
  git_commit: string;
  parent: string | null;
  parents?: string[];
  branch: string;
  sequence: number;
  note: string;
  actor: { label: string };
  created_at: string;
};

export function branchCommits(
  records: ComparisonCommit[],
  head?: string,
): ComparisonCommit[] {
  if (!head) return records;
  const byId = new Map(records.map((r) => [r.id, r]));
  const reachable = new Set<string>(),
    pending = [head];
  while (pending.length) {
    const id = pending.pop()!;
    if (reachable.has(id)) continue;
    reachable.add(id);
    const record = byId.get(id);
    if (record)
      pending.push(
        ...(record.parents || (record.parent ? [record.parent] : [])),
      );
  }
  return records.filter((r) => reachable.has(r.id));
}

export function patchLineKind(line: string): string {
  if (
    line.startsWith("+++") ||
    line.startsWith("---") ||
    line.startsWith("diff --git") ||
    line.startsWith("index ")
  )
    return "file-header";
  if (line.startsWith("@@")) return "hunk";
  if (line.startsWith("+")) return "added";
  if (line.startsWith("-")) return "removed";
  return "same";
}
