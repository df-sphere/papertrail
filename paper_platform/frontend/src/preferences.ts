type BooleanPreferenceName =
  | "emailNotifications"
  | "emailComments"
  | "emailChatMentions"
  | "emailTasks"
  | "emailGeneralComments"
  | "hideResolvedGeneralConversations"
  | "showPaperComments"
  | "showExperimentComments"
  | "showResolvedPaperComments"
  | "showResolvedExperimentComments"
  | "autoCompile"
  | "darkMode"
  | "originalPaperColors";
export type Preferences = Record<BooleanPreferenceName, boolean> & {
  pdfZoom: number;
};
export type PreferenceName = keyof Preferences;
type Storage = Pick<globalThis.Storage, "getItem" | "removeItem">;

export const defaultPreferences: Preferences = {
  emailNotifications: false,
  emailComments: true,
  emailChatMentions: true,
  emailTasks: true,
  emailGeneralComments: false,
  pdfZoom: 100,
  hideResolvedGeneralConversations: false,
  showPaperComments: true,
  showExperimentComments: false,
  showResolvedPaperComments: false,
  showResolvedExperimentComments: false,
  autoCompile: false,
  darkMode: false,
  originalPaperColors: false,
};

function legacyKey(username: string) {
  return `papertrail:preferences:v1:${encodeURIComponent(username)}`;
}

export function browserStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

// Read only for migration. New choices are never written to browser storage.
export function readLegacyPreferences(
  username: string,
  storage: Storage | null,
) {
  const result: Partial<Preferences> = {};
  if (!username || !storage) return result;
  try {
    const value = JSON.parse(storage.getItem(legacyKey(username)) || "null");
    if (!value || typeof value !== "object" || Array.isArray(value))
      return result;
    for (const name of [
      "autoCompile",
      "darkMode",
      "originalPaperColors",
    ] as const) {
      if (typeof value[name] === "boolean") result[name] = value[name];
    }
    if (typeof value.alwaysShowComments === "boolean")
      result.showExperimentComments = value.alwaysShowComments;
  } catch {
    /* Missing or blocked storage does not affect database preferences. */
  }
  return result;
}

export function clearLegacyPreferences(
  username: string,
  storage: Storage | null,
) {
  try {
    if (username) storage?.removeItem(legacyKey(username));
  } catch {
    /* Repeated imports are safe: the server only fills unset fields. */
  }
}
