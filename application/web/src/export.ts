// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The state of the work: which faults are open, and which are really corrected. */

import type { Fault, Site } from "./client";
import rgaa from "./rgaa.json";

export interface Sorted {
  questions: Fault[];
  open: Fault[];
  doubts: Fault[];
  fixed: Fault[];
  dismissed: Fault[];
}

const WEIGHT = { critical: 0, serious: 1, moderate: 2, minor: 3 };
const weight = (fault: Fault) => (fault.impact ? WEIGHT[fault.impact] : 4);

/** What came back first, then what stops people the most, then what is found the most often. */
function first(one: Fault, other: Fault): number {
  return (
    Number(other.state === "returned") - Number(one.state === "returned") ||
    weight(one) - weight(other) ||
    other.occurrences - one.occurrences ||
    one.number - other.number
  );
}

export function sort(site: Site): Sorted {
  const asked = (fault: Fault) => fault.maybe !== null || fault.asked_by.length > 0;
  const of = (...states: Fault["state"][]) =>
    site.faults.filter((fault) => states.includes(fault.state)).sort(first);
  return {
    questions: site.faults.filter((fault) => fault.maybe),
    open: of("open", "returned", "claimed"),
    doubts: of("doubt"),
    // Not before a person says whether it is not simply somewhere else.
    fixed: of("fixed").filter((fault) => !asked(fault)),
    dismissed: of("dismissed"),
  };
}

export const criterion = (number: string): string =>
  (rgaa.criteria as Record<string, string>)[number] ?? "";
