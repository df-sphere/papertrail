import { useEffect, useRef, useState } from "react";

type User = { id: string; username: string; name: string };
type Request = <T>(path: string, method?: string, body?: unknown) => Promise<T>;

export function UserAccounts({
  request,
  revision,
  removed,
}: {
  request: Request;
  revision: number;
  removed: () => Promise<void>;
}) {
  const [users, setUsers] = useState<User[]>([]);
  const [target, setTarget] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const submitting = useRef(false);
  const generation = useRef(0);
  async function load() {
    const gen = ++generation.current;
    setLoading(true);
    setError("");
    try {
      const result = await request<User[]>("users/");
      if (gen === generation.current) setUsers(result);
    } catch (problem) {
      if (gen === generation.current) setError((problem as Error).message);
    } finally {
      if (gen === generation.current) setLoading(false);
    }
  }
  useEffect(() => {
    void load();
    return () => {
      generation.current++;
    };
  }, [revision, request]);
  async function remove() {
    if (!target || submitting.current) return;
    const user = target;
    submitting.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await request(`users/${user.id}/remove/`, "POST", { confirmed: true });
      generation.current++;
      setUsers((rows) => rows.filter((row) => row.id !== user.id));
      setTarget(null);
      setMessage(
        `${user.username} removed. Their contributions are preserved.`,
      );
      try {
        await removed();
      } catch {
        setError(
          "User removed, but paper recipients could not refresh. Reopen the paper to refresh them.",
        );
      }
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="user-management" aria-labelledby="active-users-heading">
      <h3 id="active-users-heading">Active users</h3>
      <button
        type="button"
        disabled={busy || loading}
        onClick={() => void load()}
      >
        Refresh accounts
      </button>
      {loading && <p role="status">Loading accounts…</p>}
      <ul className="paper-member-list" aria-label="Active users">
        {users.map((user) => (
          <li key={user.id}>
            <span>
              {user.name || user.username} <small>@{user.username}</small>
            </span>
            {user.username === "root" ? (
              <span className="tag">Protected</span>
            ) : (
              <button
                type="button"
                disabled={busy || loading}
                onClick={() => {
                  setTarget(user);
                  setError("");
                  setMessage("");
                }}
              >
                Remove user <span className="sr-only">{user.username}</span>
              </button>
            )}
          </li>
        ))}
      </ul>
      {target && (
        <div
          className="removal-confirmation"
          role="group"
          aria-label={`Remove user ${target.username}`}
        >
          <p>
            Remove <strong>@{target.username}</strong> from the site? This
            deactivates their login, removes access to all papers and revokes
            their agents. Their papers, comments and other contributions remain.
          </p>
          <button
            type="button"
            className="danger"
            disabled={busy}
            onClick={() => void remove()}
          >
            {busy ? "Removing user…" : "Confirm remove user"}
          </button>
          <button type="button" disabled={busy} onClick={() => setTarget(null)}>
            Cancel
          </button>
        </div>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}

export function CreateUserForm({
  request,
  onCreated,
}: {
  request: <T>(path: string, method: string, body: unknown) => Promise<T>;
  onCreated?: (username: string) => void;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [created, setCreated] = useState("");
  const submitting = useRef(false);
  return (
    <section className="user-management" aria-labelledby="users-heading">
      <h3 id="users-heading">Users</h3>
      <p>
        Only root can create human accounts. Each user can create their own
        agents.
      </p>
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          if (submitting.current) return;
          const form = event.currentTarget,
            values = new FormData(form);
          submitting.current = true;
          setBusy(true);
          setError("");
          setCreated("");
          try {
            const user = await request<{ username: string }>("users/", "POST", {
              username: values.get("create_account_username"),
              name: values.get("create_account_name"),
              password: values.get("create_account_password"),
            });
            form.reset();
            setCreated(user.username);
            onCreated?.(user.username);
          } catch (problem) {
            setError((problem as Error).message);
          } finally {
            submitting.current = false;
            setBusy(false);
          }
        }}
      >
        <fieldset disabled={busy}>
          <legend>Create a user</legend>
          <label>
            New username
            <input
              name="create_account_username"
              autoComplete="section-create username"
              required
              maxLength={150}
            />
          </label>
          <label>
            Display name (optional)
            <input
              name="create_account_name"
              autoComplete="off"
              maxLength={80}
            />
          </label>
          <label>
            Initial password
            <input
              name="create_account_password"
              type="password"
              autoComplete="section-create new-password"
              required
              minLength={12}
              maxLength={1000}
            />
          </label>
          <small>
            At least 12 characters. The user can change it in Profile &amp;
            password.
          </small>
          <button className="primary">
            {busy ? "Creating user…" : "Create user"}
          </button>
        </fieldset>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {created && (
        <p role="status">
          Created {created}. Use Add a collaborator to grant access to a paper.
        </p>
      )}
    </section>
  );
}
