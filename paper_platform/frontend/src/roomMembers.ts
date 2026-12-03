export type RoomPerson = { id: string; username: string; can_remove?: boolean };
export type RoomAgentMember = {
  id: string;
  label: string;
  can_remove: boolean;
};
export type RoomRemovalTarget = {
  key: string;
  kind: "user" | "agent";
  label: string;
  self: boolean;
  blocked: string;
  payload: { user_id: string } | { agent_id: string };
};

export function roomRemovalTargets(
  people: RoomPerson[],
  agents: RoomAgentMember[],
  username: string,
): RoomRemovalTarget[] {
  return [
    ...people
      .filter((person) => person.can_remove)
      .map((person) => ({
        key: `user:${person.id}`,
        kind: "user" as const,
        label: person.username,
        self: person.username === username,
        blocked:
          people.length <= 1
            ? "Add another person before the last person leaves."
            : "",
        payload: { user_id: person.id },
      })),
    ...agents
      .filter((agent) => agent.can_remove)
      .map((agent) => ({
        key: `agent:${agent.id}`,
        kind: "agent" as const,
        label: agent.label,
        self: false,
        blocked: "",
        payload: { agent_id: agent.id },
      })),
  ];
}

export function filterRoomRemovalTargets(
  targets: RoomRemovalTarget[],
  search: string,
) {
  const query = search.trim().toLocaleLowerCase();
  return targets.filter((target) =>
    target.label.toLocaleLowerCase().includes(query),
  );
}

export function selectedRoomRemovalTarget(
  targets: RoomRemovalTarget[],
  key: string,
) {
  return targets.find((target) => target.key === key && !target.blocked);
}
