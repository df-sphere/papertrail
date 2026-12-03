import { useEffect, useRef, useState } from "react";

type User = { id: string; username: string; name: string };
type Member = { user__username: string; role: string };
type Request = <T>(path: string, method?: string, body?: unknown) => Promise<T>;

export function Collaborators({
  paperId,
  paperName,
  createdUser,
  revision,
  request,
  changed,
}: {
  paperId: string;
  paperName: string;
  createdUser: string;
  revision: number;
  request: Request;
  changed: () => Promise<void>;
}) {
  const [users, setUsers] = useState<User[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [selected, setSelected] = useState("");
  const [role, setRole] = useState("editor");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [removeTarget, setRemoveTarget] = useState("");
  const generation = useRef(0),
    submitting = useRef(false);
  const mounted = useRef(true),
    queuedReload = useRef<string | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const current = members.find((m) => m.user__username === selected);
  const owner = current?.role === "owner";
  const unchanged = current?.role === role;

  async function reload(preferred?: string) {
    if (submitting.current) {
      queuedReload.current = preferred || "";
      return;
    }
    const gen = ++generation.current;
    setLoading(true);
    setLoadError("");
    try {
      const [accounts, attached] = await Promise.all([
        request<User[]>("users/"),
        request<Member[]>(`papers/${paperId}/members/`),
      ]);
      if (gen !== generation.current) return;
      setUsers(accounts);
      setMembers(attached);
      if (preferred && accounts.some((u) => u.username === preferred)) {
        setSelected(preferred);
        setRole(
          attached.find((m) => m.user__username === preferred)?.role ||
            "editor",
        );
      } else {
        setSelected((old) =>
          accounts.some((u) => u.username === old) ? old : "",
        );
      }
    } catch (problem) {
      if (gen === generation.current) setLoadError((problem as Error).message);
    } finally {
      if (gen === generation.current) setLoading(false);
    }
  }
  useEffect(() => {
    void reload(createdUser);
    return () => {
      generation.current++;
    };
  }, [paperId, createdUser, revision, request]);

  async function save(removing = "") {
    if (
      submitting.current ||
      loading ||
      (!removing && (!selected || owner || unchanged)) ||
      loadError
    )
      return;
    submitting.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const attached = await request<Member[]>(
        `papers/${paperId}/members/${removing ? "remove/" : ""}`,
        "POST",
        removing
          ? { username: removing, confirmed: true }
          : { username: selected, role },
      );
      if (!mounted.current) return;
      setMembers(attached);
      setRemoveTarget("");
      setMessage(
        removing
          ? `${removing} no longer has access to ${paperName}. Their account and contributions remain.`
          : `${selected} ${current ? "now has" : "added with"} ${role} access to ${paperName}.`,
      );
      try {
        await changed();
      } catch {
        if (mounted.current)
          setError(
            "Access was saved, but recipient lists could not refresh. Reopen the paper to refresh them.",
          );
      }
    } catch (problem) {
      if (mounted.current) setError((problem as Error).message);
    } finally {
      submitting.current = false;
      if (mounted.current) {
        setBusy(false);
        if (queuedReload.current !== null) {
          const preferred = queuedReload.current;
          queuedReload.current = null;
          void reload(preferred);
        }
      }
    }
  }

  return (
    <section
      className="collaborator-management"
      aria-labelledby="collaborators-heading"
    >
      <h3 id="collaborators-heading">Add a collaborator</h3>
      <p>
        Selected paper: <strong>{paperName}</strong>
      </p>
      <button
        type="button"
        disabled={loading || busy}
        onClick={() => void reload()}
      >
        Refresh users
      </button>
      {loading && <p role="status">Loading users and paper access…</p>}
      {loadError && (
        <p className="error" role="alert">
          Could not load users: {loadError} Use Refresh users to retry.
        </p>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <fieldset disabled={loading || busy || !!loadError}>
          <legend>Paper access</legend>
          <label>
            User to add
            <select
              aria-label="User to add"
              required
              value={selected}
              onChange={(event) => {
                const value = event.target.value;
                setSelected(value);
                setRole(
                  members.find((m) => m.user__username === value)?.role ||
                    "editor",
                );
                setMessage("");
                setError("");
              }}
            >
              <option value="">Select an existing user</option>
              {[false, true].map((attached) => (
                <optgroup
                  key={String(attached)}
                  label={
                    attached ? "Already on this paper" : "Not on this paper"
                  }
                >
                  {users
                    .filter(
                      (user) =>
                        members.some(
                          (m) => m.user__username === user.username,
                        ) === attached,
                    )
                    .map((user) => {
                      const member = members.find(
                        (m) => m.user__username === user.username,
                      );
                      return (
                        <option
                          key={user.id}
                          value={user.username}
                          disabled={member?.role === "owner"}
                        >
                          {user.name
                            ? `${user.name} (@${user.username})`
                            : user.username}
                          {member ? ` — ${member.role}` : ""}
                        </option>
                      );
                    })}
                </optgroup>
              ))}
            </select>
          </label>
          <label>
            Collaborator role
            <select
              aria-label="Collaborator role"
              value={role}
              onChange={(event) => {
                setRole(event.target.value);
                setMessage("");
                setError("");
              }}
            >
              <option value="editor">Editor</option>
              <option value="reviewer">Reviewer</option>
            </select>
          </label>
          <button
            type="submit"
            className="primary"
            disabled={!selected || !!owner || unchanged}
          >
            {busy ? "Saving access…" : current ? "Update role" : "Add to paper"}
          </button>
        </fieldset>
        {selected && unchanged && !message && (
          <p>
            {selected} already has {role} access. Choose a different role to
            update it.
          </p>
        )}
        {message && (
          <p className="collaborator-success" role="status">
            {message}
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
      <h4>Users on this paper ({members.length})</h4>
      <p>
        Editors can change their own branches. Reviewers can read and discuss.
        Master content is restricted to root and its authorized agents.
      </p>
      <ul className="paper-member-list" aria-label="Users on this paper">
        {members.map((member) => (
          <li key={member.user__username}>
            <span>
              {users.find((u) => u.username === member.user__username)?.name ||
                member.user__username}{" "}
              <small>@{member.user__username}</small>
            </span>
            <span className="tag">{member.role}</span>
            {member.user__username === "root" ? (
              <small>Protected</small>
            ) : (
              <button
                type="button"
                disabled={busy || loading || !!loadError}
                onClick={() => {
                  setRemoveTarget(member.user__username);
                  setError("");
                  setMessage("");
                }}
              >
                Remove from paper{" "}
                <span className="sr-only">{member.user__username}</span>
              </button>
            )}
          </li>
        ))}
      </ul>
      {removeTarget && (
        <div
          className="removal-confirmation"
          role="group"
          aria-label={`Remove ${removeTarget} from paper`}
        >
          <p>
            Remove <strong>@{removeTarget}</strong> from{" "}
            <strong>{paperName}</strong>? They and their agents will lose access
            to this paper. Their account, contributions and access to other
            papers remain.
          </p>
          <button
            type="button"
            className="danger"
            disabled={busy || loading}
            onClick={() => void save(removeTarget)}
          >
            {busy ? "Removing access…" : "Confirm remove from paper"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setRemoveTarget("")}
          >
            Cancel
          </button>
        </div>
      )}
    </section>
  );
}
