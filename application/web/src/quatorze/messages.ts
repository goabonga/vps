// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { ApiError } from "./client";
import { t } from "./texts";

/** What to say about a call that failed. */
export function messageOf(error: unknown): string {
  if (!(error instanceof ApiError)) return t.failed;
  const named = t.namedErrors[error.code];
  if (named) {
    const name = error.details.name;
    const names = ["recipes", "menus", "dishes", "names"].flatMap((key) => error.names(key));
    const separator = error.code === "cycle" ? " → " : ", ";
    return named(typeof name === "string" ? name : names.join(separator));
  }
  return t.errors[error.code] ?? t.failed;
}
