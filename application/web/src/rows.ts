// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Check, Log } from "./client";

export interface Row {
  code: string;
  title: string;
  level: "error" | "warning";
  /** For each check shown, the oldest first: whether it had this fault. */
  cells: boolean[];
  count: number;
  /** When the last versions no longer have it: since which one. */
  gone: string;
}

/** How many checks fit in the table. */
export const SHOWN = 30;

const has = (check: Check, code: string) =>
  check.errors.includes(code) || check.warnings.includes(code);

/** The faults of a tool, the ones that are still there and that come back the most first. */
export function rowsOf(log: Log): { checks: Check[]; rows: Row[] } {
  const checks = log.checks.slice(0, SHOWN).reverse();
  const codes = [...new Set(checks.flatMap((check) => [...check.errors, ...check.warnings]))];
  const rows = codes.map((code): Row => {
    const cells = checks.map((check) => has(check, code));
    const last = cells.lastIndexOf(true);
    // Only a new version can be the reason: another invoice may just not have the fault.
    const next = checks.slice(last + 1).find((one) => one.version !== checks[last]?.version);
    const gone = next?.version ?? "";
    return {
      code,
      title: log.titles[code] ?? code,
      level: checks.some((check) => check.errors.includes(code)) ? "error" : "warning",
      cells,
      count: cells.filter(Boolean).length,
      gone,
    };
  });
  rows.sort(
    (a, b) =>
      Number(Boolean(a.gone)) - Number(Boolean(b.gone)) ||
      Number(a.level === "warning") - Number(b.level === "warning") ||
      b.count - a.count ||
      a.code.localeCompare(b.code),
  );
  return { checks, rows };
}
