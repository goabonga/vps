// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import { ApiError } from "./client";

const POLL = 3000;

export interface Data<T> {
  value?: T;
  /** The code of the error of the last try. What was read before stays. */
  error?: string;
  reload: () => void;
}

/** Reads something, and reads it again while it says that it is going to change. */
export function useData<T>(read: () => Promise<T>, changing: (value: T) => boolean): Data<T> {
  const [state, setState] = useState<{ value?: T; error?: string }>({});
  const [turn, setTurn] = useState(0);

  useEffect(() => {
    let current = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const next = () => {
      timer = setTimeout(() => (document.hidden ? next() : run()), POLL);
    };
    const run = () => {
      read().then(
        (value) => {
          if (current) {
            setState({ value });
            if (changing(value)) {
              next();
            }
          }
        },
        (error: unknown) => {
          if (current) {
            const code = error instanceof ApiError ? error.code : "unavailable";
            setState((before) => ({ value: before.value, error: code }));
          }
        },
      );
    };
    run();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [read, changing, turn]);

  return { ...state, reload: useCallback(() => setTurn((value) => value + 1), []) };
}

/** Runs an action of a button: whether it is running, and its error. */
export function useAction(): {
  busy: boolean;
  error: string;
  run: (action: () => Promise<void>) => void;
} {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = (action: () => Promise<void>) => {
    setBusy(true);
    setError("");
    action()
      .catch((problem: unknown) =>
        setError(problem instanceof ApiError ? problem.code : "unavailable"),
      )
      .finally(() => setBusy(false));
  };
  return { busy, error, run };
}
