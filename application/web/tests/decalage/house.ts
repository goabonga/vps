// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Makes consumptions whose every half-hour is known, to check the amounts by hand. */

import { type Curve, buildCurve } from "../../src/decalage/curve";
import type { MeterFile } from "../../src/decalage/meter";
import { MINUTE, addDays, dayBounds, wallAt } from "../../src/decalage/time";

/** The energy of each half-hour in Wh, or null when it was not measured. */
export type House = (date: string, minute: number) => number | null;

export function meterFile(first: string, last: string, house: House): MeterFile {
  const file: MeterFile = { meter: "", readings: [], days: new Map(), missing: 0 };
  const [start] = dayBounds(first);
  const [, end] = dayBounds(last);
  for (let at = start; at < end; at += 30 * MINUTE) {
    const { date, minute } = wallAt(at);
    const wh = house(date, minute);
    if (wh === null) file.missing += 1;
    else file.readings.push({ start: at, end: at + 30 * MINUTE, wh });
  }
  return file;
}

export function curveOf(first: string, last: string, house: House): Curve {
  return buildCurve([meterFile(first, last, house)]);
}

export function daily(first: string, count: number, wh: (date: string) => number): MeterFile {
  const dates = Array.from({ length: count }, (_, index) => addDays(first, index));
  return { meter: "", readings: [], days: new Map(dates.map((d) => [d, wh(d)])), missing: 0 };
}

export const sum = (values: Iterable<number>) =>
  [...values].reduce((total, value) => total + (value || 0), 0);
