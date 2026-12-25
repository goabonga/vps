// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The consumption of a house, half-hour by half-hour, from one or many files.
 *
 * A half-hour is either measured, estimated from the energy of its day, or unknown. An unknown one
 * is never a zero: it takes no part in any amount.
 */

import { FileError, type MeterFile } from "./meter";
import { MINUTE, addDays, dayBounds, daysBetween, wallAt, weekday } from "./time";

export const SLOT = 30 * MINUTE;
const BINS = 48;
/** A bill covers a year: what is older is left out. */
export const MAX_DAYS = 365;
/** The days that say how the energy of another day is spread. */
const NEIGHBOURS = 10;
/** They are all of the same season: at most this number of days further than the nearest one. */
const SAME_SEASON = 14;
export const MIN_COMPLETE_DAYS = 5;

export interface Day {
  date: string;
  /** Its place in the arrays of the curve, which holds 46, 48 or 50 half-hours. */
  from: number;
  to: number;
  complete: boolean;
  /** Its energy in Wh, when a file of daily energy gave it. */
  total?: number;
}

export interface Curve {
  /** The first instant. The half-hour i starts SLOT * i later. */
  start: number;
  /** The energy of each half-hour in Wh, or NaN. */
  wh: Float64Array;
  /** 1 when the energy was spread from the total of the day. */
  estimated: Uint8Array;
  days: Day[];
  /** The half-hours that two files measured differently: the last file wins. */
  conflicts: number;
  /**
   * How far the measured energy is from the daily energy of the same days, in parts of one. Nothing
   * when no day has both.
   */
  drift?: number;
}

export const instantAt = (curve: Curve, slot: number) => curve.start + slot * SLOT;

/** Puts the files together. The same line in two files counts once. */
export function buildCurve(files: MeterFile[], maxDays = MAX_DAYS): Curve {
  const meters = new Set(files.map((file) => file.meter).filter(Boolean));
  if (meters.size > 1) throw new FileError("several_meters");

  const readings = new Map<number, { end: number; wh: number }>();
  const totals = new Map<string, number>();
  let conflicts = 0;
  for (const file of files) {
    for (const { start, end, wh } of file.readings) {
      const known = readings.get(start);
      if (known && (known.end !== end || Math.abs(known.wh - wh) > 1)) conflicts += 1;
      readings.set(start, { end, wh });
    }
    for (const [date, wh] of file.days) totals.set(date, wh);
  }

  let first = "9999-12-31";
  let last = "0000-01-01";
  const include = (date: string) => {
    if (date < first) first = date;
    if (date > last) last = date;
  };
  for (const start of readings.keys()) include(wallAt(start).date);
  for (const date of totals.keys()) include(date);
  if (first > last) throw new FileError("empty");
  if (daysBetween(first, last) >= maxDays) first = addDays(last, 1 - maxDays);

  const [start] = dayBounds(first);
  const [, end] = dayBounds(last);
  const count = (end - start) / SLOT;
  const wh = new Float64Array(count);
  const minutes = new Float64Array(count);
  for (const [from, reading] of readings) {
    // A long interval is shared by the half-hours that it covers.
    for (let at = from; at < reading.end;) {
      const slot = Math.floor((at - start) / SLOT);
      const until = Math.min(reading.end, start + (slot + 1) * SLOT);
      if (slot >= 0 && slot < count) {
        wh[slot]! += (reading.wh * (until - at)) / (reading.end - from);
        minutes[slot]! += (until - at) / MINUTE;
      }
      at = until;
    }
  }
  for (let slot = 0; slot < count; slot += 1) {
    // Two files with different steps may cover the same half-hour twice.
    if (minutes[slot]! < 29.99) wh[slot] = NaN;
    else wh[slot]! *= 30 / minutes[slot]!;
  }

  const days: Day[] = [];
  for (let date = first; date <= last; date = addDays(date, 1)) {
    const [from, to] = dayBounds(date).map((instant) => (instant - start) / SLOT);
    const complete = wh.subarray(from, to).every((value) => !Number.isNaN(value));
    days.push({ date, from: from!, to: to!, complete, total: totals.get(date) });
  }
  const curve: Curve = { start, wh, estimated: new Uint8Array(count), days, conflicts };

  const both = days.filter((day) => day.complete && day.total !== undefined);
  const daily = both.reduce((sum, day) => sum + day.total!, 0);
  if (daily > 0) {
    curve.drift = both.reduce((sum, day) => sum + energyOf(curve, day), 0) / daily - 1;
  }
  return curve;
}

/** The known energy of a day, in Wh. */
export function energyOf(curve: Curve, day: Day): number {
  let sum = 0;
  for (let slot = day.from; slot < day.to; slot += 1) sum += curve.wh[slot] || 0;
  return sum;
}

/** Saturdays and Sundays are not spent as the other days. */
const kindOf = (date: string) => weekday(date) >= 5;

/** How many days separate two moments of the year, whatever the year. */
function seasonGap(one: string, other: string): number {
  const gap = Math.abs(daysBetween(one, other)) % 365;
  return Math.min(gap, 365 - gap);
}

/**
 * How the energy of a day is spread over the 48 half-hours of the clock: as on average on the
 * complete days of the same kind that are the nearest in the year.
 */
export function profileFor(curve: Curve, date: string, awayFrom = -1): Float64Array | undefined {
  const complete = curve.days.filter(
    (day) => day.complete && energyOf(curve, day) > 0 && seasonGap(day.date, date) > awayFrom,
  );
  const alike = complete.filter((day) => kindOf(day.date) === kindOf(date));
  const near = (alike.length ? alike : complete)
    .map((day) => ({ day, gap: seasonGap(day.date, date) }))
    .sort((one, other) => one.gap - other.gap);
  const chosen = near.slice(0, NEIGHBOURS).filter(({ gap }) => gap <= near[0]!.gap + SAME_SEASON);
  if (!chosen.length) return undefined;
  const shares = new Float64Array(BINS);
  for (const { day } of chosen) {
    const energy = energyOf(curve, day);
    for (let slot = day.from; slot < day.to; slot += 1) {
      const bin = Math.floor(wallAt(instantAt(curve, slot)).minute / 30);
      shares[bin]! += curve.wh[slot]! / energy / chosen.length;
    }
  }
  return shares;
}

/** Spreads the energy of a day that is not measured yet over its unknown half-hours. */
function spread(curve: Curve, day: Day, left: number, profile: Float64Array): void {
  const weights: [number, number][] = [];
  for (let slot = day.from; slot < day.to; slot += 1) {
    if (!Number.isNaN(curve.wh[slot])) continue;
    weights.push([slot, profile[Math.floor(wallAt(instantAt(curve, slot)).minute / 30)]!]);
  }
  const sum = weights.reduce((total, [, weight]) => total + weight, 0);
  for (const [slot, weight] of weights) {
    curve.wh[slot] = sum > 0 ? (left * weight) / sum : left / weights.length;
    curve.estimated[slot] = 1;
  }
}

/**
 * Uses the energy of the days whose half-hours are not all known. The total of the day is exact,
 * only its hours are estimated. It needs a few complete days, else nothing is known of the hours.
 */
export function fillFromDays(curve: Curve): Curve {
  if (curve.days.filter((day) => day.complete).length < MIN_COMPLETE_DAYS) return curve;
  const filled = { ...curve, wh: curve.wh.slice(), estimated: curve.estimated.slice() };
  for (const day of curve.days) {
    if (day.complete || day.total === undefined) continue;
    const profile = profileFor(curve, day.date);
    if (profile) spread(filled, day, Math.max(0, day.total - energyOf(curve, day)), profile);
  }
  return filled;
}

/**
 * The measured days, estimated as if their hours were not known, from days that are at least a week
 * away in the year. Comparing the two says how far an estimate is.
 */
export function rehearse(curve: Curve): { real: Curve; guessed: Curve } | undefined {
  const real = { ...curve, wh: new Float64Array(curve.wh.length).fill(NaN) };
  const guessed = { ...real, wh: real.wh.slice(), estimated: curve.estimated.slice() };
  let count = 0;
  for (const day of curve.days) {
    const profile = day.complete ? profileFor(curve, day.date, 7) : undefined;
    if (!profile) continue;
    real.wh.set(curve.wh.subarray(day.from, day.to), day.from);
    spread(guessed, day, energyOf(curve, day), profile);
    count += 1;
  }
  return count ? { real, guessed } : undefined;
}

export interface Coverage {
  first: string;
  last: string;
  slots: number;
  measured: number;
  estimated: number;
  missing: number;
}

export function coverageOf(curve: Curve): Coverage {
  const slots = curve.wh.length;
  const missing = curve.wh.reduce((sum, value) => sum + (Number.isNaN(value) ? 1 : 0), 0);
  const estimated = curve.estimated.reduce((sum, value) => sum + value, 0);
  const [first, last] = [curve.days[0]!.date, curve.days.at(-1)!.date];
  return { first, last, slots, missing, estimated, measured: slots - missing - estimated };
}
