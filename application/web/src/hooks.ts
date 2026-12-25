// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import { type Client, messageOf } from "./client";

export interface Loaded<T> {
  data?: T;
  error?: string;
  reload: () => void;
}

export function useData<T>(client: Client, path: string): Loaded<T> {
  const [state, setState] = useState<{ path: string; data?: T; error?: string }>({ path });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    client
      .get<T>(path, controller.signal)
      .then((data) => setState({ path, data }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setState({ path, error: messageOf(error) });
        }
      });
    return () => controller.abort();
  }, [client, path, turn]);
  const reload = useCallback(() => setTurn((value) => value + 1), []);
  return { ...(state.path === path ? state : {}), reload };
}

/** Runs one action at a time, and keeps what went wrong. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = useCallback(async (action: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run };
}
