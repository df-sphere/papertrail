export type SectionTab = {
  id: string;
  title: string;
  description: string;
  position: number;
  removed?: boolean;
  paper_link?: {
    page: number;
    manuscript_sha256: string;
    commit_id: string;
  } | null;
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
  return Object.values(tabs)
    .filter((tab) => !tab.removed)
    .sort((a, b) => a.position - b.position || a.id.localeCompare(b.id));
}

export function sectionExperiments(
  experiments: Experiment[],
  sectionId: string,
) {
  return experiments.filter(
    (ex) => !ex.deleted && ex.tab_ids?.includes(sectionId),
  );
}

export function unassignedExperiments(
  experiments: Experiment[],
  tabs: SectionTab[],
) {
  const active = new Set(
    tabs.filter((tab) => !tab.removed).map((tab) => tab.id),
  );
  return experiments.filter(
    (ex) => !ex.deleted && !ex.tab_ids?.some((id) => active.has(id)),
  );
}

export function paperDestination(
  tab: SectionTab,
  commit: string,
  manuscript?: string,
) {
  const link = tab.paper_link;
  if (!link) return null;
  const stale = link.manuscript_sha256 !== manuscript;
  return { page: link.page, commit: stale ? link.commit_id : commit, stale };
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
