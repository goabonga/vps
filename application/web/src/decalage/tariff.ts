// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the energy of a house costs with each option of the regulated tariff. */

import { type Curve, SLOT, instantAt } from "./curve";
import { MINUTE, addDays, offsetAt } from "./time";

export const OPTIONS = ["base", "dual", "tempo"] as const;
export type Option = (typeof OPTIONS)[number];

export const COLOURS = ["blue", "white", "red"] as const;
export type Colour = (typeof COLOURS)[number];

/** Hours of the clock, in minutes since midnight. A range may go over midnight. */
export interface Range {
  from: number;
  to: number;
}

/** The off-peak hours of the house: since 2025 they may not be the same in summer. */
export interface OffPeak {
  winter: Range[];
  summer: Range[];
}

/** The winter of the meters goes from the 1st of November to the 31st of March. */
export function isSummer(date: string): boolean {
  const month = Number(date.slice(5, 7));
  return month >= 4 && month <= 10;
}

/** A day of Tempo starts at 6:00: the night before has the colour of the day before. */
const TEMPO_DAY = 6 * 60;
const TEMPO_NIGHT = 22 * 60;

/** The minutes that two ranges share, from a minute to another one of the same day. */
function shared(from: number, to: number, range: Range): number {
  const pieces =
    range.to > range.from
      ? [[range.from, range.to]]
      : [
          [range.from, 1440],
          [0, range.to],
        ];
  return pieces.reduce(
    (sum, [start, end]) => sum + Math.max(0, Math.min(to, end!) - Math.max(from, start!)),
    0,
  );
}

/** How many minutes a day the ranges last. */
export function lengthOf(ranges: Range[]): number {
  return ranges.reduce((sum, range) => sum + shared(0, 1440, range), 0);
}

/** The energy of a period in Wh, split as each option counts it. */
export interface Energies {
  slots: number;
  estimated: number;
  total: number;
  peak: number;
  off: number;
  /** Peak then off-peak hours of the blue, white and red days. */
  tempo: [number, number, number, number, number, number];
}

const nothing = (): Energies => ({
  slots: 0,
  estimated: 0,
  total: 0,
  peak: 0,
  off: 0,
  tempo: [0, 0, 0, 0, 0, 0],
});

export function sumOf(all: Iterable<Energies>): Energies {
  const sum = nothing();
  for (const one of all) {
    for (const key of ["slots", "estimated", "total", "peak", "off"] as const) sum[key] += one[key];
    one.tempo.forEach((wh, index) => (sum.tempo[index]! += wh));
  }
  return sum;
}

/** The colour of a day, or nothing when it is not known. */
export type Colours = (date: string) => Colour | undefined;

/** What each half-hour is for the tariffs: it only depends on the clock. */
export interface Calendar {
  /** The part of the half-hour in the off-peak hours of the house, or NaN without a colour. */
  offPeak: Float64Array;
  /** The place of the half-hour in the energies of Tempo. */
  tempo: Uint8Array;
  month: string[];
}

export function calendarOf(curve: Curve, offPeak: OffPeak, colours: Colours): Calendar {
  const count = curve.wh.length;
  const calendar: Calendar = {
    offPeak: new Float64Array(count),
    tempo: new Uint8Array(count),
    month: new Array<string>(count),
  };
  for (const { date, from, to } of curve.days) {
    const midnight = Date.parse(`${date}T00:00:00Z`);
    const ranges = isSummer(date) ? offPeak.summer : offPeak.winter;
    const [night, today] = [colours(addDays(date, -1)), colours(date)];
    for (let slot = from; slot < to; slot += 1) {
      const instant = instantAt(curve, slot);
      const minute = (instant + offsetAt(instant) * MINUTE - midnight) / MINUTE;
      const colour = minute < TEMPO_DAY ? night : today;
      const minutes = ranges.reduce((sum, range) => sum + shared(minute, minute + 30, range), 0);
      calendar.offPeak[slot] = colour ? Math.min(1, minutes / 30) : NaN;
      const isNight = minute < TEMPO_DAY || minute >= TEMPO_NIGHT;
      calendar.tempo[slot] = colour ? COLOURS.indexOf(colour) * 2 + (isNight ? 1 : 0) : 0;
      calendar.month[slot] = date.slice(0, 7);
    }
  }
  return calendar;
}

/**
 * The energy of each month. A half-hour without a measure, or without a colour, counts for no
 * option: they all pay for the same energy, and can be compared.
 */
export function energiesOf(curve: Curve, calendar: Calendar): Map<string, Energies> {
  const months = new Map<string, Energies>();
  for (let slot = 0; slot < curve.wh.length; slot += 1) {
    const wh = curve.wh[slot]!;
    const offPeak = calendar.offPeak[slot]!;
    if (Number.isNaN(wh) || Number.isNaN(offPeak)) continue;
    const key = calendar.month[slot]!;
    let month = months.get(key);
    if (!month) months.set(key, (month = nothing()));
    month.slots += 1;
    month.total += wh;
    if (curve.estimated[slot]) month.estimated += wh;
    month.off += wh * offPeak;
    month.peak += wh * (1 - offPeak);
    month.tempo[calendar.tempo[slot]!]! += wh;
  }
  return months;
}

/** Prices with taxes: a subscription in euros a year, the energy in euros per kWh. */
export interface Prices {
  base: { subscription: number; kwh: number } | null;
  dual: { subscription: number; peak: number; off: number };
  tempo: {
    subscription: number;
    /** In the order of the energies. */
    kwh: [number, number, number, number, number, number];
  } | null;
}

/** The half-hours of a year: the subscription is paid for the ones that are counted. */
const YEAR_SLOTS = (365 * 24 * 60 * MINUTE) / SLOT;

/** The cost in euros, or nothing when the option does not exist for this house. */
export function costOf(option: Option, prices: Prices, energies: Energies): number | null {
  const years = energies.slots / YEAR_SLOTS;
  const { total, peak, off, tempo } = energies;
  if (option === "base") {
    const price = prices.base;
    return price && price.subscription * years + (total / 1000) * price.kwh;
  }
  if (option === "dual") {
    const price = prices.dual;
    return price.subscription * years + (peak * price.peak + off * price.off) / 1000;
  }
  const price = prices.tempo;
  if (!price) return null;
  const energy = tempo.reduce((sum, wh, index) => sum + (wh / 1000) * price.kwh[index]!, 0);
  return price.subscription * years + energy;
}

/**
 * The part of the energy that must be used in the off-peak hours for this option to cost as much as
 * the base one. Nothing when one of them always wins.
 */
export function evenShare(prices: Prices, energies: Energies): number | null {
  const { base, dual } = prices;
  if (!base || !energies.total || dual.peak <= dual.off) return null;
  const more = (dual.subscription - base.subscription) * (energies.slots / YEAR_SLOTS);
  const share = (dual.peak - base.kwh + more / (energies.total / 1000)) / (dual.peak - dual.off);
  return share > 0 && share < 1 ? share : null;
}
