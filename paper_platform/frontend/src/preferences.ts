export type PreferenceName =
  "alwaysShowComments" | "autoCompile" | "darkMode" | "originalPaperColors";
type Storage = Pick<globalThis.Storage, "getItem" | "setItem">;
type Preferences = Record<PreferenceName, boolean>;

function key(username: string) {
  return `papertrail:preferences:v1:${encodeURIComponent(username)}`;
}

export function browserStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function readPreferences(
  username: string,
  storage: Storage | null,
): Preferences {
  const defaults = {
    alwaysShowComments: false,
    autoCompile: false,
    darkMode: false,
    originalPaperColors: false,
  };
  if (!username || !storage) return defaults;
  try {
    const value = JSON.parse(storage.getItem(key(username)) || "null");
    if (!value || typeof value !== "object") return defaults;
    return {
      alwaysShowComments: value.alwaysShowComments === true,
      autoCompile: value.autoCompile === true,
      darkMode: value.darkMode === true,
      originalPaperColors: value.originalPaperColors === true,
    };
  } catch {
    return defaults;
  }
}

export function writePreference(
  username: string,
  name: PreferenceName,
  value: boolean,
  storage: Storage | null,
): boolean {
  if (!username || !storage) return false;
  try {
    const preferences = readPreferences(username, storage);
    storage.setItem(
      key(username),
      JSON.stringify({ ...preferences, [name]: value }),
    );
    return true;
  } catch {
    return false;
  }
}
