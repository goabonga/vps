// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { isHeld, type Result } from "./client";

/** The weeks that one accident empties: planned in the basket, and not expected any more. */
export function consequences(result: Result, key: string): { line: string; weeks: string[] }[] {
  const found = new Map<string, string[]>();
  for (const basket of result.baskets) {
    for (const item of basket.items) {
      const wasHeld = isHeld({ ...item, expected: item.planned });
      const touched = item.causes.some((one) => one.planting === key || one.by === key);
      if (wasHeld && !isHeld(item) && touched) {
        found.set(item.line, [...(found.get(item.line) ?? []), basket.week]);
      }
    }
  }
  return [...found].map(([line, weeks]) => ({ line, weeks }));
}
