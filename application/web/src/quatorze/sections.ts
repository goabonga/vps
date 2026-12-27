// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The dishes by section, each section where its first dish is. */
export function bySection<T extends { section: string }>(dishes: readonly T[]): [string, T[]][] {
  const sections = new Map<string, T[]>();
  for (const dish of dishes) {
    sections.set(dish.section, [...(sections.get(dish.section) ?? []), dish]);
  }
  return [...sections];
}
