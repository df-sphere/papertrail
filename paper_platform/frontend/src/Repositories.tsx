import { useEffect, useRef, useState } from "react";
import type { Branch } from "./Review";

type API = <T>(
  path: string,
  method?: string,
  body?: unknown,
  key?: string,
) => Promise<T>;
type SSHKey = {
  id: string;
  git_url: string;
  public_key: string;
  fingerprint: string;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_message: string;
};
type Connection = { ok: boolean; message: string; checked_at: string };

function PublicKey({ identity }: { identity: SSHKey }) {
  const [message, setMessage] = useState("");
  return (
    <div className="repository-key">
      <label>
        Repository public key
        <textarea
          readOnly
          rows={3}
          value={identity.public_key}
          spellCheck={false}
          onFocus={(event) => event.target.select()}
        />
      </label>
      <small>
        Key fingerprint: <code>{identity.fingerprint}</code>
      </small>
      <button
        type="button"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(identity.public_key);
            setMessage("Public key copied.");
          } catch {
            setMessage("Select the public key above and copy it manually.");
          }
        }}
      >
        Copy public key
      </button>
      {message && <small role="status">{message}</small>}
      <p className="muted">
        Add this public key to your Git provider’s repository access keys
        (called deploy keys on GitHub), with write access enabled. The private
        key stays on this server.
      </p>
    </div>
  );
}

function RepositoryKeys({ api }: { api: API }) {
  const [keys, setKeys] = useState<SSHKey[]>([]),
    [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  useEffect(() => {
    let live = true;
    api<SSHKey[]>("account/ssh-keys/")
      .then((value) => {
        if (live) setKeys(value);
      })
      .catch((problem) => {
        if (live) setError(problem.message);
      });
    return () => {
      live = false;
    };
  }, [api]);
  return (
    <div className="repository-keys">
      <h3>SSH repository keys</h3>
      <p className="muted">
        Generate a key while adding a paper. Existing keys remain available here
        for copying and connection tests.
      </p>
      {keys.map((identity) => (
        <details className="repository-row" key={identity.id}>
          <summary>{identity.git_url}</summary>
          <PublicKey identity={identity} />
          <button
            type="button"
            disabled={!!busy}
            onClick={async () => {
              setBusy(identity.id);
              setError("");
              try {
                const result = await api<Connection>(
                  "account/repository-connection/",
                  "POST",
                  { git_url: identity.git_url, ssh_key_id: identity.id },
                );
                setKeys((current) =>
                  current.map((key) =>
                    key.id === identity.id
                      ? {
                          ...key,
                          last_test_ok: result.ok,
                          last_test_at: result.checked_at,
                          last_test_message: result.message,
                        }
                      : key,
                  ),
                );
              } catch (problem) {
                setError((problem as Error).message);
              } finally {
                setBusy("");
              }
            }}
          >
            {busy === identity.id ? "Testing…" : "Test connection"}
          </button>
          {identity.last_test_at && (
            <p
              className={`connection-result ${identity.last_test_ok ? "success" : "failure"}`}
              role="status"
            >
              {identity.last_test_message}
              <small>
                Last tested: {new Date(identity.last_test_at).toLocaleString()}
              </small>
            </p>
          )}
        </details>
      ))}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
export const syncLabels: Record<string, string> = {
  local_only: "Local only",
  pending: "Waiting to push",
  syncing: "Pushing…",
  synchronized: "Synchronized",
  failed: "Not synchronized",
};

export function BranchSync({
  branches,
  branch,
  unavailable,
  discussion,
}: {
  branches: Branch[];
  branch: string;
  unavailable: boolean;
  discussion?: { state: string; message: string; checked_at: string | null };
}) {
  const current = branches.find((item) => item.name === branch)?.sync;
  const failed = branches.filter((item) => item.sync?.state === "failed");
  return (
    <div className="branch-sync">
      {discussion?.state === "failed" && (
        <div className="sync-warning" role="alert">
          <strong>
            Comments are saved in the database, but their Git backup failed.
          </strong>
          <p>{discussion.message} The service retries automatically.</p>
        </div>
      )}
      {discussion && (
        <div className="comment-backup-status">
          Comment backup{" "}
          <span className={`sync-badge ${discussion.state}`}>
            {syncLabels[discussion.state] || discussion.state}
          </span>
        </div>
      )}
      {!!failed.length && (
        <div className="sync-warning" role="alert">
          <strong>
            Changes are saved locally, but upstream synchronization failed.
          </strong>
          <p>
            {failed.map((item) => item.name).join(", ")}:{" "}
            {failed[0].sync?.message} The service retries automatically.
          </p>
        </div>
      )}
      <details>
        <summary>
          Branch synchronization{" "}
          <span
            className={`sync-badge ${unavailable ? "pending" : current?.state || "local_only"}`}
          >
            {unavailable
              ? "Status unavailable"
              : syncLabels[current?.state || "local_only"]}
          </span>
        </summary>
        {unavailable && (
          <p className="muted">
            Could not refresh synchronization status. Reconnecting
            automatically.
          </p>
        )}
        <div className="sync-table">
          <table>
            <thead>
              <tr>
                <th>Branch</th>
                <th>Status</th>
                <th>Last checked</th>
              </tr>
            </thead>
            <tbody>
              {branches.map((item) => (
                <tr key={item.name}>
                  <td>{item.name}</td>
                  <td>
                    <span
                      className={`sync-badge ${item.sync?.state || "local_only"}`}
                    >
                      {unavailable
                        ? "Status unavailable"
                        : syncLabels[item.sync?.state || "local_only"]}
                    </span>
                    {item.sync?.state === "failed" && (
                      <small>{item.sync.message}</small>
                    )}
                  </td>
                  <td>
                    {item.sync?.checked_at
                      ? new Date(item.sync.checked_at).toLocaleString()
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

export function AddPaperForm({
  api,
  added,
}: {
  api: API;
  added: (id: string) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [url, setUrl] = useState(""),
    [keys, setKeys] = useState<SSHKey[]>([]);
  const [useServer, setUseServer] = useState(false);
  const [action, setAction] = useState("");
  const [connection, setConnection] = useState<
    (Connection & { signature: string }) | null
  >(null);
  const identity = keys.find((key) => key.git_url === url.trim());
  const connectionSignature = JSON.stringify({
    git_url: url.trim(),
    ssh_key_id: useServer ? null : identity?.id,
  });
  const ready = connection?.ok && connection.signature === connectionSignature;
  useEffect(() => {
    let live = true;
    api<SSHKey[]>("account/ssh-keys/")
      .then((value) => {
        if (live) setKeys(value);
      })
      .catch((problem) => {
        if (live) setError(problem.message);
      });
    return () => {
      live = false;
    };
  }, [api]);
  const request = useRef({
    id: crypto.randomUUID(),
    key: crypto.randomUUID(),
    signature: "",
  });
  return (
    <form
      className="editor-form"
      onSubmit={async (event) => {
        event.preventDefault();
        if (busy || !ready) return;
        const form = new FormData(event.currentTarget);
        const values = {
          git_url: String(form.get("git_url")).trim(),
          title: String(form.get("title")).trim(),
          ...(useServer ? {} : { ssh_key_id: identity!.id }),
        };
        const signature = JSON.stringify(values);
        if (
          request.current.signature &&
          signature !== request.current.signature
        )
          request.current = {
            id: crypto.randomUUID(),
            key: crypto.randomUUID(),
            signature,
          };
        request.current.signature = signature;
        setBusy(true);
        setError("");
        try {
          const record = await api<{ paper_id: string }>(
            "papers/",
            "POST",
            { id: request.current.id, ...values },
            request.current.key,
          );
          await added(record.paper_id);
        } catch (problem) {
          setError((problem as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <p>
        Clone an empty repository to start a paper, or restore an existing
        Papertrail repository with its branches, experiments, comments, and
        files.
      </p>
      <label>
        SSH repository URL
        <input
          name="git_url"
          required
          maxLength={2000}
          placeholder="git@github.com:team/paper.git"
          disabled={busy}
          autoComplete="off"
          value={url}
          onChange={(event) => {
            setUrl(event.target.value);
            setConnection(null);
            setError("");
          }}
        />
      </label>
      <div className="ssh-setup">
        <h3>Repository access</h3>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={useServer}
            disabled={busy}
            onChange={(event) => {
              setUseServer(event.target.checked);
              setConnection(null);
              setError("");
            }}
          />
          Use existing server SSH configuration
        </label>
        {useServer ? (
          <p className="muted">
            Use the service account’s configured SSH keys or agent. This is
            useful for existing host aliases and proxy settings.
          </p>
        ) : identity ? (
          <PublicKey key={identity.id} identity={identity} />
        ) : (
          <>
            <p className="muted">
              Generate a dedicated key, then authorize its public key for this
              repository at your Git provider.
            </p>
            <button
              type="button"
              disabled={busy || !url.trim()}
              onClick={async () => {
                setBusy(true);
                setAction("generate");
                setError("");
                setConnection(null);
                try {
                  const key = await api<SSHKey>("account/ssh-keys/", "POST", {
                    git_url: url.trim(),
                  });
                  setKeys((current) => [
                    ...current.filter((item) => item.id !== key.id),
                    key,
                  ]);
                } catch (problem) {
                  setError((problem as Error).message);
                } finally {
                  setBusy(false);
                  setAction("");
                }
              }}
            >
              {action === "generate"
                ? "Generating…"
                : "Generate repository key"}
            </button>
          </>
        )}
        <button
          type="button"
          disabled={busy || !url.trim() || (!useServer && !identity)}
          onClick={async () => {
            setBusy(true);
            setAction("test");
            setError("");
            setConnection(null);
            try {
              const result = await api<Connection>(
                "account/repository-connection/",
                "POST",
                {
                  git_url: url.trim(),
                  ...(useServer ? {} : { ssh_key_id: identity!.id }),
                },
              );
              setConnection({ ...result, signature: connectionSignature });
            } catch (problem) {
              setError((problem as Error).message);
            } finally {
              setBusy(false);
              setAction("");
            }
          }}
        >
          {action === "test" ? "Testing…" : "Test connection"}
        </button>
        {connection && connection.signature === connectionSignature && (
          <p
            className={`connection-result ${connection.ok ? "success" : "failure"}`}
            role={connection.ok ? "status" : "alert"}
          >
            {connection.message}
          </p>
        )}
      </div>
      <label>
        Title for an empty repository
        <input
          name="title"
          maxLength={240}
          placeholder="Untitled paper"
          disabled={busy}
        />
      </label>
      <small>
        Existing Papertrail repositories keep their saved title. Other
        repository formats are rejected.
      </small>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy || !ready}>
        {busy && !action ? "Cloning and validating…" : "Clone and add paper"}
      </button>
    </form>
  );
}

export function PaperManagement({
  papers,
  api,
  add,
  removed,
}: {
  papers: {
    id: string;
    title: string;
    git_url?: string;
    ssh_key_id?: string | null;
  }[];
  api: API;
  add: () => void;
  removed: (id: string) => Promise<void>;
}) {
  const [confirm, setConfirm] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <section className="paper-management">
      <h3>Papers</h3>
      <p className="muted">
        Each paper has its own repository. Saved changes are pushed
        automatically; every branch is checked periodically.
      </p>
      <button onClick={add} disabled={busy}>
        Add paper
      </button>
      {papers.map((paper) => (
        <div className="repository-row" key={paper.id}>
          <strong>{paper.title}</strong>
          <small>
            {paper.git_url || "Local paper · no upstream configured"}
          </small>
          {paper.git_url && (
            <small>
              {paper.ssh_key_id
                ? "Dedicated repository SSH key"
                : "Server SSH configuration"}
            </small>
          )}
          {confirm === paper.id ? (
            <div>
              <p>
                Remove this paper from the website and stop synchronization? Its
                upstream repository and retained local history will be kept.
              </p>
              <div className="inline">
                <button
                  className="danger"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    setError("");
                    try {
                      await api(`papers/${paper.id}/`, "DELETE");
                      await removed(paper.id);
                      setConfirm("");
                    } catch (problem) {
                      setError((problem as Error).message);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {busy ? "Removing…" : "Confirm removal"}
                </button>
                <button disabled={busy} onClick={() => setConfirm("")}>
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <button className="subtle" onClick={() => setConfirm(paper.id)}>
              Remove paper
            </button>
          )}
        </div>
      ))}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <RepositoryKeys api={api} />
    </section>
  );
}
