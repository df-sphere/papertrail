import { useState } from "react";
export type Request = <T>(
  path: string,
  method?: string,
  body?: unknown,
  key?: string,
  options?: { signal?: AbortSignal },
) => Promise<T>;
type Permissions = {
  permissions: Record<string, string>;
  capabilities: Record<string, string>;
};
export function AgentPermissions({
  id,
  request,
}: {
  id: string;
  request: Request;
}) {
  const [value, setValue] = useState<Permissions | null>(null);
  const [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function load() {
    setBusy(true);
    setError("");
    try {
      setValue(await request<Permissions>(`agents/${id}/permissions/`));
      setOpen(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="agent-permissions">
      <button
        disabled={busy}
        onClick={() => (open ? setOpen(false) : void load())}
      >
        {open ? "Hide permissions" : "Permissions"}
      </button>
      {error && <p role="alert">{error}</p>}
      {open && value && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              setValue(
                await request(`agents/${id}/permissions/`, "PATCH", {
                  permissions: value.permissions,
                }),
              );
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <p>
            Saved to your account. Your paper access and branch ownership still
            apply. “Review first” in a task always requires your approval.
          </p>
          <label className="agent-commit-option">
            <input
              type="checkbox"
              checked={value.permissions.publish === "allowed"}
              disabled={busy}
              onChange={(e) =>
                setValue({
                  ...value,
                  permissions: {
                    ...value.permissions,
                    publish: e.target.checked ? "allowed" : "approval",
                  },
                })
              }
            />
            Allow this agent to commit without human approval
          </label>
          <p className="agent-commit-help">
            Off by default: paper, experiment and section changes stay in drafts
            for human review. Assistance inside an open editor always stays in
            that editor’s draft, even when this permission is enabled.
          </p>
          {Object.entries(value.capabilities)
            .filter(([key]) => key !== "publish")
            .map(([key, label]) => (
              <label key={key}>
                {label}
                <select
                  disabled={busy}
                  aria-label={label}
                  value={value.permissions[key]}
                  onChange={(e) =>
                    setValue({
                      ...value,
                      permissions: {
                        ...value.permissions,
                        [key]: e.target.value,
                      },
                    })
                  }
                >
                  <option value="disabled">Disabled</option>
                  <option value="approval">Requires approval</option>
                  <option value="allowed">Allowed</option>
                </select>
              </label>
            ))}
          <button disabled={busy}>
            {busy ? "Saving…" : "Save permissions"}
          </button>
        </form>
      )}
    </div>
  );
}
