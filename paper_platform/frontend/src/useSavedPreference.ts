import { useState } from "react";
import {
  browserStorage,
  readPreferences,
  writePreference,
  type PreferenceName,
} from "./preferences";

export function useSavedPreference(username: string, name: PreferenceName) {
  const [choice, setChoice] = useState(() => ({
    username,
    value: readPreferences(username, browserStorage())[name],
    failed: false,
  }));
  // Switching accounts must never display or write the previous user's value.
  const value =
    choice.username === username
      ? choice.value
      : readPreferences(username, browserStorage())[name];
  function update(next: boolean) {
    const saved = writePreference(username, name, next, browserStorage());
    setChoice({ username, value: next, failed: !saved });
  }
  return [
    value,
    update,
    choice.username === username && choice.failed,
  ] as const;
}
