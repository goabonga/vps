// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { createElement, useState } from "react";

import { explain } from "./api";
import { Notice } from "./ui";

/** Runs an action once at a time, and keeps what went wrong. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>): Promise<void> {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(explain(failure));
    } finally {
      setBusy(false);
    }
  }
  return {
    busy,
    run,
    failure: error ? createElement(Notice, { kind: "error" as const, children: error }) : null,
  };
}

/** The browser saves the file, and the page stays. */
export function save(url: string): void {
  const link = document.createElement("a");
  link.href = url;
  link.rel = "noopener";
  document.body.append(link);
  link.click();
  link.remove();
}
