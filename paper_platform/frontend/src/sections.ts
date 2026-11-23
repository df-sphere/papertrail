export type SectionTab = {
  id: string;
  title: string;
  description: string;
  position: number;
};
export type Target = { kind: string; id: string };
export type Metric = {
  name: string;
  unit: string;
  reference: string;
  group: string;
  aggregation: string;
  run_id: string;
  value: number | null;
};
export type Experiment = {
  id: string;
  number?: number;
  title: string;
  question: string;
  status: string;
  summary?: string;
  conclusions?: string;
  metrics: Metric[];
  scripts?: { name: string; content: string }[];
  tab_ids?: string[];
  deleted?: unknown;
  evidence?: import("./evidence").Evidence;
};

export function orderedTabs(tabs: Record<string, SectionTab> = {}) {
  return Object.values(tabs).sort(
    (a, b) => a.position - b.position || a.id.localeCompare(b.id),
  );
}

export function visibleTab(
  selected: string,
  tabs: Record<string, SectionTab> = {},
) {
  return selected.startsWith("section:") && !tabs[selected.slice(8)]
    ? "Paper"
    : selected;
}

export function tabTarget(tab: string): Target {
  return tab === "Paper"
    ? { kind: "paper", id: "paper" }
    : {
        kind: "tab",
        id: tab.startsWith("section:") ? tab.slice(8) : tab.toLowerCase(),
      };
}

export function discussionTab(target: Target) {
  if (target.kind === "paper") return "Paper";
  if (target.kind === "task") return "Pending";
  if (target.kind === "experiment") return "Experiments";
  return (
    (
      {
        experiments: "Experiments",
        pending: "Pending",
        history: "History",
      } as Record<string, string>
    )[target.id] || "section:" + target.id
  );
}

export function moveTab(tabs: SectionTab[], id: string, direction: -1 | 1) {
  const ids = tabs.map((t) => t.id),
    index = ids.indexOf(id),
    next = index + direction;
  if (index < 0 || next < 0 || next >= ids.length) return ids;
  [ids[index], ids[next]] = [ids[next], ids[index]];
  return ids;
}
