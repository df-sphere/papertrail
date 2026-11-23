export type CommentActor = {
  label: string;
  kind: string;
  username?: string;
  name?: string;
  owner_username?: string;
};

export type Recipient = {
  kind: "general" | "user" | "agent";
  id?: string;
  label: string;
  username?: string;
  name?: string;
  owner_username?: string;
};

export function commentAuthor(actor: CommentActor): string {
  if (actor.kind === "agent") {
    return actor.name && actor.owner_username
      ? `${actor.name} (${actor.owner_username})`
      : actor.label;
  }
  return actor.username || actor.label;
}

export function recipientLabel(recipient?: Recipient): string {
  return !recipient || recipient.kind === "general"
    ? "General"
    : recipient.label;
}

export function recipientCommand(value: string, participants: Recipient[]) {
  if (value === "general") return { kind: "general" };
  const recipient = participants.find((item) => item.id === value);
  if (!recipient) throw new Error("Choose an available recipient or General.");
  return { kind: recipient.kind, id: recipient.id };
}
