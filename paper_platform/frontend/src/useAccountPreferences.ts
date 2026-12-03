import { useCallback, useEffect, useRef, useState } from "react";
import {
  browserStorage,
  clearLegacyPreferences,
  defaultPreferences,
  readLegacyPreferences,
  type PreferenceName,
  type Preferences,
} from "./preferences";

type Request = <T>(path: string, method?: string, body?: unknown) => Promise<T>;
const endpoint = "account/preferences/";

export function useAccountPreferences(username: string, request: Request) {
  const [state, setState] = useState({
    username: "",
    values: defaultPreferences,
    ready: false,
    saving: false,
    error: "",
  });
  const generation = useRef(0);
  const pending = useRef(false);
  const activeUser = useRef(username);
  activeUser.current = username;
  const current = state.username === username;

  const reload = useCallback(async () => {
    if (!username || pending.current) return;
    const gen = ++generation.current;
    pending.current = true;
    setState((old) =>
      old.username === username
        ? { ...old, saving: true, error: "" }
        : {
            username,
            values: defaultPreferences,
            ready: false,
            saving: true,
            error: "",
          },
    );
    try {
      const storage = browserStorage();
      const legacy = readLegacyPreferences(username, storage);
      const values = Object.keys(legacy).length
        ? await request<Preferences>(endpoint, "POST", legacy)
        : await request<Preferences>(endpoint);
      if (gen !== generation.current || activeUser.current !== username) return;
      clearLegacyPreferences(username, storage);
      setState({ username, values, ready: true, saving: false, error: "" });
    } catch {
      if (gen === generation.current && activeUser.current === username)
        setState((old) => ({
          username,
          values: old.username === username ? old.values : defaultPreferences,
          ready: old.username === username && old.ready,
          saving: false,
          error: "Could not load your preferences. Please retry.",
        }));
    } finally {
      if (gen === generation.current) pending.current = false;
    }
  }, [username, request]);

  useEffect(() => {
    pending.current = false;
    if (!username)
      setState({
        username: "",
        values: defaultPreferences,
        ready: false,
        saving: false,
        error: "",
      });
    void reload();
    const refresh = () => {
      void reload();
    };
    window.addEventListener("focus", refresh);
    return () => {
      generation.current++;
      window.removeEventListener("focus", refresh);
    };
  }, [reload]);

  async function update<K extends PreferenceName>(name: K, value: Preferences[K]) {
    if (!username || !current || !state.ready || pending.current) return;
    pending.current = true;
    const gen = ++generation.current;
    const previous = state.values;
    setState({
      ...state,
      values: { ...previous, [name]: value },
      saving: true,
      error: "",
    });
    try {
      const values = await request<Preferences>(endpoint, "PATCH", {
        [name]: value,
      });
      if (gen === generation.current && activeUser.current === username)
        setState({ username, values, ready: true, saving: false, error: "" });
    } catch {
      if (gen === generation.current && activeUser.current === username)
        setState({
          username,
          values: previous,
          ready: true,
          saving: false,
          error:
            "Could not save your preference. Please try changing it again.",
        });
    } finally {
      if (gen === generation.current) pending.current = false;
    }
  }

  return {
    values: current ? state.values : defaultPreferences,
    ready: current && state.ready,
    saving: current && state.saving,
    error: current ? state.error : "",
    update,
    reload,
  };
}
