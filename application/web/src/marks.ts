// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Fault, Report, Seen } from "./client";

export type Face = "recto" | "verso";

export interface Mark {
  number: number;
  level: Fault["level"];
}

/** The number of the first fault of each field of the XML. */
export function marksOf(faults: Fault[]): Map<string, Mark> {
  const marks = new Map<string, Mark>();
  faults.forEach((fault, index) => {
    const spot = fault.spots[0];
    if (spot?.path && !marks.has(spot.path)) {
      marks.set(spot.path, { number: index + 1, level: fault.level });
    }
  });
  return marks;
}

/** Where a fault is on the pages, when it is there. */
export function placeOf(report: Report, index: number): Seen | undefined {
  const term = report.faults[index]?.spots[0]?.term;
  return report.matches.find((one) => one.term === term)?.seen[0];
}

export function isOnPage(report: Report, index: number): boolean {
  const seen = placeOf(report, index);
  return seen !== undefined && seen.page < report.pages.length;
}
