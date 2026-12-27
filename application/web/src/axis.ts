// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { between } from "./weeks";

/** The weeks that a drawing shows, from the first sowing to the last basket. */
export interface Axis {
  first: string;
  count: number;
}

export function axisOf(weeks: string[]): Axis {
  const sorted = [...weeks].sort();
  const first = sorted[0] ?? "";
  return { first, count: between(first, sorted.at(-1) ?? first) + 1 };
}

/** The place of some weeks, both included, on an axis. */
export function span(axis: Axis, first: string, last: string) {
  const start = Math.max(0, between(axis.first, first));
  const end = Math.min(axis.count, between(axis.first, last) + 1);
  return {
    left: `${(100 * start) / axis.count}%`,
    width: `${(100 * Math.max(0, end - start)) / axis.count}%`,
  };
}
