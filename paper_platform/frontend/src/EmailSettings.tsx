import { useEffect, useRef, useState } from "react";
import type { Request } from "./AgentPermissions";
import type { useAccountPreferences } from "./useAccountPreferences";

type EmailState = {
  address: string;
  verified: boolean;
  configured: boolean;
  delivery_status: string;
  delivery_error: string;
  missing_configuration?: string[];
};
export function EmailSettings({
  request,
  preferences,
}: {
  request: Request;
  preferences: ReturnType<typeof useAccountPreferences>;
}) {
  const [state, setState] = useState<EmailState | null>(null);
  const [address, setAddress] = useState(""),
    [code, setCode] = useState("");
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [message, setMessage] = useState("");
  const gate = useRef(false);
  useEffect(() => {
    let active = true;
    void request<EmailState>("account/email/")
      .then((value) => {
        if (active) {
          setState(value);
          setAddress(value.address);
        }
      })
      .catch((problem) => {
        if (active) setError(problem.message);
      });
    return () => {
      active = false;
    };
  }, [request]);
  async function act(
    path: string,
    method: string,
    body?: unknown,
    success = "",
  ) {
    if (gate.current) return;
    gate.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const value = await request<EmailState>(path, method, body);
      setState(value);
      setAddress(value.address);
      setCode("");
      setMessage(success);
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="email-settings card" aria-labelledby="email-heading">
      <h3 id="email-heading">Email notifications</h3>
      <p>
        Receive requests for you and your agents. Your email address is private
        and saved to your account.
      </p>
      {!state && !error && <p role="status">Loading email settings…</p>}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {!state && error && (
        <button onClick={() => void act("account/email/", "GET")}>
          Retry email settings
        </button>
      )}
      {state && (
        <>
          {!state.configured && (
            <div className="banner">
              Email sending is not configured yet. You can save your address and
              preferences now; verification and delivery become available when
              the administrator connects Resend.
              {state.missing_configuration && (
                <p>
                  Server configuration needed:{" "}
                  {state.missing_configuration.join(", ")}.
                </p>
              )}
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void act(
                "account/email/",
                "PATCH",
                { email: address },
                state.configured
                  ? "Address saved. A verification code will be emailed shortly if verification is needed."
                  : "Address saved. Verification is waiting for email setup.",
              );
            }}
          >
            <label>
              Email address
              <input
                type="email"
                autoComplete="email"
                value={address}
                required
                maxLength={254}
                onChange={(e) => setAddress(e.target.value)}
                disabled={busy}
              />
            </label>
            <div className="inline">
              <button disabled={busy} type="submit">
                Save email address
              </button>
              {state.address && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void act(
                      "account/email/",
                      "DELETE",
                      {},
                      "Email address removed. Notifications will no longer be delivered.",
                    )
                  }
                >
                  Remove email address
                </button>
              )}
            </div>
          </form>
          {state.address && (
            <p role="status">
              <strong>{state.verified ? "Verified" : "Not verified"}</strong> ·{" "}
              {state.address}
            </p>
          )}
          {state.address && !state.verified && state.configured && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void act(
                  "account/email/verify/",
                  "POST",
                  { code },
                  "Email verified. You can now enable email notifications.",
                );
              }}
            >
              <label>
                Verification code
                <input
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required
                  value={code}
                  disabled={busy}
                  onChange={(e) => setCode(e.target.value)}
                />
              </label>
              <div className="inline">
                <button disabled={busy}>Verify email</button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void act(
                      "account/email/resend/",
                      "POST",
                      {},
                      "A new verification code is queued. Check your inbox shortly.",
                    )
                  }
                >
                  Send verification code
                </button>
              </div>
              <small>
                Codes expire after 30 minutes. You can request another after 60
                seconds.
              </small>
            </form>
          )}
          {message && <p role="status">{message}</p>}
          {state.delivery_error && (
            <p className="error" role="status">
              {state.delivery_error}
            </p>
          )}
          {state.delivery_status === "pending" && (
            <small>Delivery queued.</small>
          )}
          <button
            className="subtle"
            disabled={busy}
            onClick={() => void act("account/email/", "GET")}
          >
            Refresh email status
          </button>
          <fieldset disabled={busy || preferences.saving}>
            <legend>Email preferences</legend>
            {(
              [
                ["emailNotifications", "Enable email notifications"],
                ["emailComments", "Comments addressed to me or my agents"],
                ["emailChatMentions", "Chat mentions of me or my agents"],
                [
                  "emailTasks",
                  "Reviews, merges and tasks needing my attention",
                ],
                [
                  "emailGeneralComments",
                  "General paper and experiment comments",
                ],
              ] as const
            ).map(([name, label]) => (
              <label className="checkbox-label" key={name}>
                <input
                  type="checkbox"
                  checked={preferences.values[name]}
                  onChange={(e) =>
                    void preferences.update(name, e.target.checked)
                  }
                />
                {label}
              </label>
            ))}
          </fieldset>
          <small>
            Notifications start after your address is verified and email is
            enabled. Switching them off also stops queued notifications. Your
            own messages do not generate emails to you.
          </small>
          {preferences.error && <p role="alert">{preferences.error}</p>}
        </>
      )}
    </section>
  );
}
