import { useRef, useState } from "react";

export function CreateUserForm({
  request,
}: {
  request: <T>(path: string, method: string, body: unknown) => Promise<T>;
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
            const user = await request<{ username: string }>(
              "users/",
              "POST",
              Object.fromEntries(values),
            );
            form.reset();
            setCreated(user.username);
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
              name="username"
              autoComplete="off"
              required
              maxLength={150}
            />
          </label>
          <label>
            Display name (optional)
            <input name="name" autoComplete="off" maxLength={80} />
          </label>
          <label>
            Initial password
            <input
              name="password"
              type="password"
              autoComplete="new-password"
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
