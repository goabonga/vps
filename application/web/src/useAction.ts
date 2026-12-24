// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { explain } from "./words";

/** Runs one action at a time, and keeps what to say when it is refused. */
export function useAction(names: Record<string, string> = {}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    if (busy) {
      return false;
    }
    setBusy(true);
    setError("");
    try {
      await action();
      return true;
    } catch (refusal) {
      setError(explain(refusal, names));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}
