// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Scale } from "./Wake";

const DAY = 86_400_000;

/** From a little before the first version to today, and at least three months. */
export function scaleOf(dates: string[], today: Date): Scale {
  const end = today.getTime();
  const first = Math.min(end, ...dates.map((date) => new Date(`${date}T12:00`).getTime()));
  const length = Math.max(90 * DAY, end - first);
  return { start: end - length * 1.03, end };
}
