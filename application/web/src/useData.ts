// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import { messageOf } from "./text";

interface Loaded<T> {
  data?: T;
  error?: string;
}

/** Loads something when `load` changes, and lets the page replace it. */
export function useData<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<Loaded<T> & { from?: unknown }>({});
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, from: load });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ error: messageOf(error), from: load });
      },
    );
    return () => controller.abort();
  }, [load]);
  const set = useCallback((data: T) => setState({ data, from: load }), [load]);
  // What was loaded for something else is not shown.
  const current: Loaded<T> = state.from === load ? state : {};
  return { data: current.data, error: current.error, set };
}
