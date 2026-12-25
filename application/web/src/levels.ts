// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Counts, Level } from "./client";

/** The severities, the worst one first. */
export const LEVELS: Level[] = ["critical", "high", "medium", "low", "none", "unknown"];

export function total(counts: Counts): number {
  return LEVELS.reduce((sum, level) => sum + (counts[level] ?? 0), 0);
}
