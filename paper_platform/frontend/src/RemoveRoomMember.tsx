import { useEffect, useRef, useState } from "react";
import {
  filterRoomRemovalTargets,
  roomRemovalTargets,
  selectedRoomRemovalTarget,
  type RoomPerson,
  type RoomAgentMember,
  type RoomRemovalTarget,
} from "./roomMembers";

export function RemoveRoomMember({
  people,
  agents,
  username,
  roomTitle,
  busy,
  remove,
}: {
  people: RoomPerson[];
  agents: RoomAgentMember[];
  username: string;
  roomTitle: string;
  busy: boolean;
  remove: (target: RoomRemovalTarget["payload"]) => Promise<void>;
}) {
  const [open, setOpen] = useState(false),
    [confirming, setConfirming] = useState(false);
  const [search, setSearch] = useState(""),
    [selected, setSelected] = useState("");
  const [saving, setSaving] = useState(false),
    [error, setError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null),
    cancel = useRef<HTMLButtonElement>(null);
  const searchInput = useRef<HTMLInputElement>(null),
    submitting = useRef(false);
  const targets = roomRemovalTargets(people, agents, username);
  const choice = selectedRoomRemovalTarget(targets, selected);
  const filtered = filterRoomRemovalTargets(targets, search);
  useEffect(() => {
    if (open && !dialog.current?.open) dialog.current?.showModal();
  }, [open]);
  useEffect(() => {
    if (!open) return;
    if (confirming) cancel.current?.focus();
    else searchInput.current?.focus();
  }, [open, confirming]);
  useEffect(() => {
    if (selected && !choice && !saving) {
      setSelected("");
      setConfirming(false);
      setError("Room membership changed. Choose a member again.");
    }
  }, [selected, choice?.key, saving]);
  function close() {
    if (submitting.current) return;
    dialog.current?.close();
    setOpen(false);
    setConfirming(false);
    setSelected("");
    setSearch("");
    setError("");
  }
  async function confirm() {
    if (!confirming || !choice || busy || submitting.current) return;
    submitting.current = true;
    setSaving(true);
    setError("");
    try {
      await remove(choice.payload);
      submitting.current = false;
      close();
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }
  if (!targets.length) return null;
  return (
    <>
      <button type="button" disabled={busy} onClick={() => setOpen(true)}>
        Remove member
      </button>
      <dialog
        className="room-remove-dialog"
        ref={dialog}
        aria-labelledby="room-remove-title"
        onCancel={(event) => {
          event.preventDefault();
          close();
        }}
        onClose={close}
      >
        <h3 id="room-remove-title">
          {confirming
            ? choice?.self
              ? "Leave room?"
              : "Confirm member removal"
            : "Remove a room member"}
        </h3>
        <p className="muted">
          Room: <strong>{roomTitle}</strong>
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {!confirming ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (choice && !busy) {
                setConfirming(true);
                setError("");
              }
            }}
          >
            <label>
              Search members
              <input
                ref={searchInput}
                type="search"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setSelected("");
                  setError("");
                }}
                placeholder="Username or agent name"
              />
            </label>
            <fieldset className="room-remove-options">
              <legend>Choose one person or agent</legend>
              {filtered.map((target) => (
                <label key={target.key} className="room-remove-option">
                  <input
                    type="radio"
                    name="remove-room-member"
                    value={target.key}
                    checked={selected === target.key}
                    disabled={!!target.blocked || busy}
                    onChange={() => {
                      setSelected(target.key);
                      setError("");
                    }}
                  />
                  <span>
                    <strong>
                      {target.label}
                      {target.self ? " (you)" : ""}
                    </strong>
                    <small>
                      {target.blocked ||
                        (target.kind === "agent"
                          ? "Agent"
                          : target.self
                            ? "Leave this room"
                            : "Person")}
                    </small>
                  </span>
                </label>
              ))}
              {!filtered.length && (
                <p className="muted">No removable members match your search.</p>
              )}
            </fieldset>
            <div className="room-remove-actions">
              <button type="button" onClick={close}>
                Cancel
              </button>
              <button className="primary" disabled={!choice || busy}>
                Continue
              </button>
            </div>
          </form>
        ) : (
          <>
            {choice && (
              <div className="room-remove-impact">
                <p>
                  {choice.self ? (
                    <>
                      You will leave <strong>{roomTitle}</strong>.
                    </>
                  ) : (
                    <>
                      Remove <strong>{choice.label}</strong> from{" "}
                      <strong>{roomTitle}</strong>?
                    </>
                  )}
                </p>
                <p>
                  {choice.kind === "user"
                    ? choice.self
                      ? "You and your agents will lose access to the room. Your agents’ automatic work in this room will be cancelled."
                      : "This person and their agents will lose access to the room. Their automatic work in this room will be cancelled."
                    : "This agent will lose access to the room, and its automatic work in this room will be cancelled."}
                </p>
                <p>
                  Existing messages and attachments will remain in the room.
                </p>
              </div>
            )}
            <div className="room-remove-actions">
              <button
                type="button"
                ref={cancel}
                disabled={saving}
                onClick={close}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => {
                  setConfirming(false);
                  setError("");
                }}
              >
                Back
              </button>
              <button
                type="button"
                className="danger"
                disabled={!choice || busy || saving}
                onClick={() => void confirm()}
              >
                {saving
                  ? "Removing…"
                  : choice?.self
                    ? "Confirm leave room"
                    : "Confirm removal"}
              </button>
            </div>
          </>
        )}
      </dialog>
    </>
  );
}
