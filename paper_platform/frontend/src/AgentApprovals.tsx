import { useEffect, useRef, useState } from "react";
import type { Request } from "./AgentPermissions";
type Approval = {
  id: string;
  agent: string;
  capability: string;
  method: string;
  path: string;
  request: unknown;
  status: string;
  expires_at: string;
  response_status: number | null;
  response: unknown;
};
export function AgentApprovals({
  request,
  blocked,
}: {
  request: Request;
  blocked: boolean;
}) {
  const [open, setOpen] = useState(() =>
    new URLSearchParams(location.search).has("approval"),
  );
  const [rows, setRows] = useState<Approval[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const selected = new URLSearchParams(location.search).get("approval");
  async function load() {
    setRows(await request<Approval[]>("approvals/"));
  }
  useEffect(() => {
    if (!open) {
      dialog.current?.close();
      return;
    }
    dialog.current?.showModal();
    let live = true;
    setBusy(true);
    setError("");
    void Promise.all([
      request<Approval[]>("approvals/"),
      selected
        ? request<Approval>(`approvals/${encodeURIComponent(selected)}/`)
        : Promise.resolve(null),
    ])
      .then(([items, item]) => {
        if (live)
          setRows(
            item ? [item, ...items.filter((row) => row.id !== item.id)] : items,
          );
      })
      .catch((e) => {
        if (live) setError(e.message);
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [open]);
  function close() {
    if (busy) return;
    setOpen(false);
    const url = new URL(location.href);
    url.searchParams.delete("approval");
    history.replaceState(null, "", url.pathname + url.search);
  }
  return (
    <>
      <button disabled={blocked} onClick={() => setOpen(true)}>
        Agent approvals
      </button>
      <dialog
        ref={dialog}
        className="staging-dialog"
        aria-label="Agent action approvals"
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
      >
        <header className="section-heading">
          <h2>Agent action approvals</h2>
          <button disabled={busy} onClick={close}>
            Close
          </button>
        </header>
        <p>
          Review the exact requested action. Approval allows the named agent to
          retry that request once, within your current access and its saved
          permissions. Passwords and file bytes are omitted from this display
          and are never retained here.
        </p>
        {error && (
          <p role="alert" className="banner error">
            {error}
          </p>
        )}
        {busy && <p role="status">Working…</p>}
        {!rows.length && !busy && <p>No requests waiting.</p>}
        {rows.map((row) => (
          <article className="card" key={row.id}>
            <h3>
              {row.agent} · {row.capability}
            </h3>
            <p>
              <code>
                {row.method} {row.path}
              </code>
            </p>
            <span className="tag">{row.status}</span>
            <pre>{JSON.stringify(row.request, null, 2)}</pre>
            <small>Expires {new Date(row.expires_at).toLocaleString()}</small>
            {row.status === "pending" && (
              <div className="editor-actions">
                {["approve", "reject"].map((action) => (
                  <button
                    key={action}
                    disabled={busy || Date.parse(row.expires_at) <= Date.now()}
                    onClick={async () => {
                      setBusy(true);
                      setError("");
                      try {
                        await request(`approvals/${row.id}/`, "POST", {
                          action,
                        });
                        await load();
                      } catch (e) {
                        setError((e as Error).message);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    {action === "approve" ? "Approve exact action" : "Reject"}
                  </button>
                ))}
              </div>
            )}
            {row.response_status && (
              <details>
                <summary>Result · HTTP {row.response_status}</summary>
                <pre>{JSON.stringify(row.response, null, 2)}</pre>
              </details>
            )}
          </article>
        ))}
      </dialog>
    </>
  );
}
