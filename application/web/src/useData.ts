// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import { ApiError } from "./client";

export interface Data<T> {
  value?: T;
  /** The code of the error of the last try. */
  error?: string;
  reload: () => void;
}

const codeOf = (error: unknown) => (error instanceof ApiError ? error.code : "unavailable");

/** Reads something each time that read changes. */
export function useData<T>(read: () => Promise<T>): Data<T> {
  const [state, setState] = useState<{ value?: T; error?: string }>({});
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    read().then(
      (value) => current && setState({ value }),
      (error: unknown) => current && setState({ error: codeOf(error) }),
    );
    return () => {
      current = false;
    };
  }, [read, turn]);
  return { ...state, reload: useCallback(() => setTurn((value) => value + 1), []) };
}

/** Runs what a button asks: whether it is running, and the code of its error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = (action: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    action()
      .catch((problem: unknown) => setError(codeOf(problem)))
      .finally(() => setBusy(false));
  };
  return { busy, error, run };
}
