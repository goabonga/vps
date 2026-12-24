// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { useEffect, useState } from "react";

import { type Answer, ApiError, ask } from "./client";

const AGAIN = 2000;

export interface Asked<T> {
  answer: T | null;
  /** The status of the api, 0 when it cannot be reached, null without a problem. */
  problem: number | null;
}

/** Asks the api, and again while the public service is being asked. */
export function useAnswer<T extends Answer>(apiUrl: string, path: string): Asked<T> {
  const [asked, setAsked] = useState<Asked<T> & { path: string }>();

  useEffect(() => {
    if (!path) {
      return;
    }
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const go = () => {
      ask<T>(apiUrl, path, controller.signal)
        .then((answer) => {
          setAsked({ path, answer, problem: null });
          if (answer.state === "pending") {
            timer = setTimeout(go, AGAIN);
          }
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            const problem = error instanceof ApiError ? error.status : 0;
            setAsked({ path, answer: null, problem });
          }
        });
    };
    go();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [apiUrl, path]);

  // What was asked for another path is not the answer to this one.
  return asked?.path === path ? asked : { answer: null, problem: null };
}
