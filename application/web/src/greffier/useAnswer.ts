// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { createContext, useContext, useEffect, useState } from "react";

import { ApiError, Register } from "./api";

export const RegisterContext = createContext(new Register(""));

export function useRegister(): Register {
  return useContext(RegisterContext);
}

export interface Answer<T> {
  data: T | undefined;
  error: ApiError | undefined;
  retry: () => void;
}

/** Asks the register when the screen appears, and when what it asks changes. */
export function useAnswer<T>(
  path: string,
  parameters: Record<string, string | number | undefined> = {},
): Answer<T> {
  const register = useRegister();
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ key: string; data?: T; error?: ApiError }>({ key: "" });
  const query = JSON.stringify(parameters);
  const key = `${path} ${query} ${attempt}`;

  useEffect(() => {
    const controller = new AbortController();
    register
      .get<T>(path, JSON.parse(query) as Record<string, string>, controller.signal)
      .then((data) => setState({ key, data }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setState({ key, error: error instanceof ApiError ? error : new ApiError(500) });
        }
      });
    return () => controller.abort();
  }, [register, path, query, key]);

  // The answer to another question is not shown.
  const current = state.key === key ? state : undefined;
  return { data: current?.data, error: current?.error, retry: () => setAttempt((n) => n + 1) };
}
