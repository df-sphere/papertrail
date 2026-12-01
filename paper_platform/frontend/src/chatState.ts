export type Request = <T>(
  path: string,
  method?: string,
  body?: unknown,
  key?: string,
) => Promise<T>;
export type DraftPayload = Record<string, unknown>;
export type DraftRecord = {
  id: string;
  paper_id: string;
  branch: string;
  base_commit: string;
  kind: string;
  target: string;
  payload: DraftPayload;
  revision: number;
  closed: boolean;
  actor: { kind?: string; label?: string };
  agent_work_pending?: boolean;
  updated_at: string;
};
export type DraftHandle = {
  paperId: string;
  label: string;
  proposalId?: string;
  flush: () => Promise<DraftRecord>;
};
let active: DraftHandle | null = null;
let proposal: {
  paperId: string;
  id: string;
  branch: string;
  base: string;
  title: string;
} | null = null;
const listeners = new Set<() => void>();
export function setChatDraft(value: DraftHandle | null) {
  active = value;
  listeners.forEach((f) => f());
}
export function getChatDraft() {
  return active;
}
export function setChatProposal(value: typeof proposal) {
  proposal = value;
  listeners.forEach((f) => f());
}
export function getChatProposal() {
  return proposal;
}
export function subscribeChatDraft(f: () => void) {
  listeners.add(f);
  return () => {
    listeners.delete(f);
  };
}
export function openChat() {
  window.dispatchEvent(new Event("papertrail-open-chat"));
}
export function draftText(payload: DraftPayload) {
  const { uploads, compile_error, ...rest } = payload;
  return JSON.stringify(rest, null, 2);
}
function stable(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([key, item]) => [key, stable(item)]),
    );
  return value;
}
export function sameDraftPayload(local: DraftPayload, saved: DraftPayload) {
  return JSON.stringify(stable(local)) === JSON.stringify(stable(saved));
}
export function mayApplyRemote(local: DraftPayload, saved: DraftPayload) {
  // Compilation feedback is not a human content edit. Still persist it through
  // sameDraftPayload so the agent receives the error that needs fixing.
  const { compile_error: localError, ...localContent } = local;
  const { compile_error: savedError, ...savedContent } = saved;
  return sameDraftPayload(localContent, savedContent);
}
export function mergeMessages<T extends { id: number }>(
  before: T[],
  incoming: T[],
): T[] {
  const rows = new Map(before.map((m) => [m.id, m]));
  incoming.forEach((m) => rows.set(m.id, m));
  return [...rows.values()].sort((a, b) => a.id - b.id);
}
export function statusLabel(status: string) {
  return (
    (
      {
        ready: "Ready · waiting for messages",
        working: "Working",
        running: "Working",
        queued: "Queued",
        waiting_approval: "Waiting for your approval",
        waiting_input: "Waiting for your answer",
        completed: "Completed",
        failed: "Failed",
        interrupted: "Interrupted · inspect before resuming",
        cancelled: "Cancelled",
        disconnected: "Disconnected",
        needs_attention: "Needs attention",
        paused: "Paused",
      } as Record<string, string>
    )[status] || status
  );
}
