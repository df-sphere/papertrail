import { useEffect, useRef, useState } from "react";
import type { Request } from "./AgentPermissions";

export type Presence = { status: string; last_seen?: string | null };
const labels: Record<string, string> = {
  online: "Online",
  away: "Away",
  offline: "Offline",
  listening: "Listening",
  working: "Working",
  paused: "Paused",
  needs_attention: "Needs attention",
  auto_reply_off: "Auto replies off",
  recently_active: "Recently active · MCP",
};
export function PresenceBadge({ value }: { value?: Presence }) {
  if (!value) return null;
  return (
    <span
      className={"presence presence-" + value.status}
      title={
        value.last_seen
          ? "Last contact: " + new Date(value.last_seen).toLocaleString()
          : "No recent connection"
      }
    >
      <span aria-hidden="true" className="presence-dot" />
      {labels[value.status] || value.status}
    </span>
  );
}
export function PresencePulse({ request }: { request: Request }) {
  const active = useRef(Date.now());
  useEffect(() => {
    let busy = false,
      stopped = false;
    const touch = () => {
      active.current = Date.now();
    };
    const pulse = async () => {
      if (busy || stopped) return;
      busy = true;
      try {
        await request("presence/", "POST", {
          active: !document.hidden && Date.now() - active.current < 180000,
        });
      } catch {
        /* Presence expires naturally; a transient connection loss needs no dialog. */
      } finally {
        busy = false;
      }
    };
    window.addEventListener("pointerdown", touch);
    window.addEventListener("keydown", touch);
    document.addEventListener("visibilitychange", pulse);
    void pulse();
    const timer = setInterval(pulse, 20000);
    return () => {
      stopped = true;
      clearInterval(timer);
      window.removeEventListener("pointerdown", touch);
      window.removeEventListener("keydown", touch);
      document.removeEventListener("visibilitychange", pulse);
    };
  }, [request]);
  return null;
}
export type AgentRequest = {
  id: string;
  agent: string;
  status: string;
  detail: string;
  review_url?: string | null;
  attention_chat_id?: string | null;
  can_manage?: boolean;
  paper_id: string;
};
const stateLabels: Record<string, string> = {
  queued: "Queued",
  working: "Working",
  replied: "Replied",
  failed: "Failed",
  cancelled: "Stopped",
  disabled: "Auto replies off",
  waiting_input: "Waiting for owner’s answer",
  waiting_approval: "Waiting for owner’s approval",
};
export function AgentRequests({
  items,
  request,
}: {
  items?: AgentRequest[];
  request: Request;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [updates, setUpdates] = useState<Record<string, AgentRequest>>({});
  useEffect(() => setUpdates({}), [items]);
  if (!items?.length) return null;
  async function act(row: AgentRequest, action: string) {
    const message =
      action === "retry"
        ? "Retry this request? Check its draft and previous execution first to avoid repeating work."
        : "Stop this agent request? Saved drafts will be retained.";
    if (!window.confirm(message)) return;
    setBusy(true);
    setError("");
    try {
      const result = await request<AgentRequest>(
        `agent-inbox/${row.id}/`,
        "POST",
        { action, confirmed: true },
        crypto.randomUUID(),
      );
      setUpdates((old) => ({ ...old, [row.id]: result }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="agent-request-list" aria-label="Agent response status">
      {items.map((item) => {
        const row = updates[item.id] || item;
        return (
          <div key={row.id} className={"agent-request-status " + row.status}>
            <span>
              <strong>{row.agent}</strong> ·{" "}
              {stateLabels[row.status] || row.status}
            </span>
            {row.review_url && <a href={row.review_url}>Review draft</a>}
            {row.attention_chat_id && (
              <button
                onClick={() =>
                  window.dispatchEvent(
                    new CustomEvent("papertrail-open-chat", {
                      detail: { id: row.attention_chat_id },
                    }),
                  )
                }
              >
                Open execution
              </button>
            )}
            {row.can_manage &&
              [
                "queued",
                "working",
                "waiting_input",
                "waiting_approval",
              ].includes(row.status) && (
                <button disabled={busy} onClick={() => void act(row, "cancel")}>
                  Stop
                </button>
              )}
            {row.can_manage && row.status === "failed" && (
              <button disabled={busy} onClick={() => void act(row, "retry")}>
                Retry
              </button>
            )}
            {row.detail && <small>{row.detail}</small>}
          </div>
        );
      })}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
export function AgentReplyPreferences({
  id,
  request,
}: {
  id: string;
  request: Request;
}) {
  const [value, setValue] = useState<{
    auto_reply_rooms: boolean;
    auto_reply_comments: boolean;
  } | null>(null);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    request<{ auto_reply_rooms: boolean; auto_reply_comments: boolean }>(
      `agents/${id}/reply-preferences/`,
    )
      .then((v) => {
        if (live) setValue(v);
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [id, request]);
  async function save(key: string, checked: boolean) {
    const previous = value;
    if (value) setValue({ ...value, [key]: checked });
    setBusy(true);
    setError("");
    try {
      setValue(
        await request(`agents/${id}/reply-preferences/`, "PATCH", {
          [key]: checked,
        }),
      );
    } catch (e) {
      setValue(previous);
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!value)
    return <p className="muted" role={error ? "alert" : "status"}>{error || "Loading automatic reply preferences…"}</p>;
  return (
    <fieldset className="agent-reply-preferences" disabled={busy || !value}>
      <legend>Automatic replies</legend>
      <label className="checkbox-label">
        <input
          type="checkbox"
          checked={value?.auto_reply_rooms || false}
          onChange={(e) => void save("auto_reply_rooms", e.target.checked)}
        />
        Respond to human mentions and direct replies in Chat rooms
      </label>
      <label className="checkbox-label">
        <input
          type="checkbox"
          checked={value?.auto_reply_comments || false}
          onChange={(e) => void save("auto_reply_comments", e.target.checked)}
        />
        Respond to paper and experiment comments addressed to this agent
      </label>
      <small>
        Saved in your account. Room membership and agent permissions apply. A
        running service handles requests automatically; other agents check
        through MCP. Draft review rules still apply.
      </small>
      {error && <p role="alert">{error}</p>}
    </fieldset>
  );
}
