// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Piece } from "./client";

interface Clash {
  planting: string;
  by: string;
  beds: string[];
  wanted: string;
  start: string;
  refused: boolean;
}

/** The beds that are booked twice, by the two plantings that want them. */
export function clashes(pieces: Piece[]): Clash[] {
  const found = new Map<string, Clash>();
  for (const { planting, by, bed, wanted, start, state } of pieces) {
    if (!by) {
      continue;
    }
    const refused = state !== "ok";
    const key = `${planting} ${by} ${start} ${state}`;
    const clash = found.get(key) ?? { planting, by, beds: [], wanted, start, refused };
    clash.beds.push(bed);
    found.set(key, clash);
  }
  return [...found.values()].sort((one, other) => one.wanted.localeCompare(other.wanted));
}
