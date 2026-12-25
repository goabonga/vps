// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Finding, Skipped } from "./client";

export type Filter = "open" | "undecided" | "settled" | "all";

export const FILTERS: Filter[] = ["open", "undecided", "settled", "all"];

export function keeps(filter: Filter, finding: Finding): boolean {
  switch (filter) {
    case "open":
      return finding.open;
    case "undecided":
      return finding.status === "undecided";
    case "settled":
      return !finding.open;
    case "all":
      return true;
  }
}

/** The vulnerabilities by component: one update of it often answers for all of them. */
export function byComponent<F extends Finding>(findings: F[]): { name: string; findings: F[] }[] {
  const groups = new Map<string, F[]>();
  for (const finding of findings) {
    const name = finding.components.map((part) => `${part.package} ${part.version}`).join(", ");
    groups.set(name, [...(groups.get(name) ?? []), finding]);
  }
  return [...groups].map(([name, members]) => ({ name, findings: members }));
}

export function byReason(skipped: Skipped[]): [Skipped["reason"], Skipped[]][] {
  const groups = new Map<Skipped["reason"], Skipped[]>();
  for (const item of skipped) {
    groups.set(item.reason, [...(groups.get(item.reason) ?? []), item]);
  }
  return [...groups];
}

/** Every version that fixes one of the components of a vulnerability. */
export function fixesOf(finding: Finding): string[] {
  return finding.components.flatMap((part) =>
    part.fixed.length ? [`${part.package} ${part.fixed.join(", ")}`] : [],
  );
}
