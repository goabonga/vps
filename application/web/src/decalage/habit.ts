// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * Moves a habit of the house to other hours: the water heater, the car, the washing.
 *
 * A meter only knows the sum of the appliances. So a use is looked for on each day, around the hour
 * that the user gives: it is there when the energy above the quiet hours of the day is enough. Only
 * the energy that is really in the curve is moved, and the days where it is not found stay as they
 * are. No amount can then come from an appliance that did not run.
 */

import { type Curve, SLOT } from "./curve";
import { DAY_MINUTES, addDays, instantOf, weekday } from "./time";

export const KINDS = ["water", "car", "washing", "other"] as const;
export type Kind = (typeof KINDS)[number];

export interface Habit {
  id: number;
  kind: Kind;
  /** The energy of one use, in kWh. */
  kwh: number;
  /** How long it lasts: a multiple of 30 minutes. */
  minutes: number;
  /** When it starts today, and when it would start: minutes since midnight. */
  from: number;
  to: number;
  /** At most this number of uses from Monday to Sunday. */
  perWeek: number;
}

/** A use may start up to 90 minutes before or after the hour that was given. */
const AROUND = 3;
/** A use may be moved up to 3 hours earlier. */
const EARLIER = 180;
/** The part of its energy that must be in the curve. */
const ENOUGH = 0.8;

export interface Move {
  curve: Curve;
  /** The measured days when the use was found and moved, and the ones where it was looked for. */
  found: number;
  looked: number;
  /** The energy that changed hours, in Wh, on measured and on estimated days. */
  wh: number;
  estimatedWh: number;
}

/** The quiet power of each day: only one tenth of its half-hours use less. */
function quietOf(curve: Curve): Float64Array {
  return Float64Array.from(curve.days, (day) => {
    const known = curve.wh.slice(day.from, day.to).filter((wh) => !Number.isNaN(wh));
    return known.sort()[Math.floor(known.length / 10)] ?? 0;
  });
}

interface Use {
  /** The first half-hour of the use, and what is taken from each of them. */
  slot: number;
  taken: number[];
  wh: number;
}

/** What can be moved: the energy of each half-hour above the quiet power of its day. */
class Source {
  private readonly left: Float64Array;

  constructor(private readonly curve: Curve) {
    this.left = curve.wh.slice();
    const quiet = quietOf(curve);
    curve.days.forEach((day, index) => {
      for (let slot = day.from; slot < day.to; slot += 1) {
        this.left[slot] = Math.max(0, this.left[slot]! - quiet[index]!);
      }
    });
  }

  above(slot: number): number {
    return this.left[slot]!;
  }

  take(slot: number, wh: number): void {
    this.left[slot]! -= wh;
  }

  /** The best place of a use around a start, when its energy is there. */
  find(start: number, wh: number, slots: number, around = AROUND): Use | undefined {
    let best: Use | undefined;
    for (let shift = 0; shift <= 2 * around; shift += 1) {
      // The nearest starts first: 0, 1, -1, 2, -2...
      const slot = start + (shift % 2 ? (shift + 1) / 2 : -shift / 2);
      if (slot < 0 || slot + slots > this.left.length) continue;
      const taken = [];
      for (let at = slot; at < slot + slots; at += 1) {
        // An unknown half-hour, or an estimated one, cannot show an appliance.
        if (Number.isNaN(this.left[at]) || this.curve.estimated[at]) break;
        taken.push(Math.min(this.left[at]!, wh / slots));
      }
      if (taken.length < slots) continue;
      const sum = taken.reduce((total, one) => total + one, 0);
      if (sum >= wh * ENOUGH && sum > (best?.wh ?? 0) + 1e-6) best = { slot, taken, wh: sum };
    }
    return best;
  }
}

/** The half-hour when the clock shows a time, on a day of the curve. */
const slotAt = (curve: Curve, date: string, minute: number) =>
  Math.floor((instantOf(date, minute) - curve.start) / SLOT);

/**
 * Where the use of a day goes. An hour that is a little earlier is on the same day, and one that is
 * much earlier is on the next day: the washing of the evening waits for the next noon.
 */
function targetOf(curve: Curve, date: string, { from, to }: Habit): number {
  return slotAt(curve, from - to > EARLIER ? addDays(date, 1) : date, to);
}

function add(curve: Curve, target: number, slots: number, wh: number): void {
  for (let at = target; at < target + slots; at += 1) curve.wh[at]! += wh / slots;
}

function isKnown(curve: Curve, target: number, slots: number): boolean {
  if (target < 0 || target + slots > curve.wh.length) return false;
  return curve.wh.subarray(target, target + slots).every((wh) => !Number.isNaN(wh));
}

/** Moves the habits one after the other. An energy that has moved is not moved again. */
export function moveHabits(original: Curve, habits: Habit[]): { curve: Curve; moves: Move[] } {
  const source = new Source(original);
  const curve = { ...original, wh: original.wh.slice() };
  const moves = habits.map((habit) => {
    const slots = Math.max(1, Math.round(habit.minutes / 30));
    const need = habit.kwh * 1000;
    const move: Move = { curve, found: 0, looked: 0, wh: 0, estimatedWh: 0 };
    const weeks = new Map<string, (Use & { target: number })[]>();
    const estimated: typeof original.days = [];

    for (const day of original.days) {
      const start = slotAt(original, day.date, habit.from);
      if (!isKnown(original, start, slots)) continue;
      if (original.estimated.subarray(start, start + slots).some(Boolean)) {
        estimated.push(day);
        continue;
      }
      move.looked += 1;
      const use = source.find(start, need, slots);
      const target = targetOf(original, day.date, habit);
      if (!use || !isKnown(original, target, slots)) continue;
      const monday = addDays(day.date, -weekday(day.date));
      weeks.set(monday, [...(weeks.get(monday) ?? []), { ...use, target }]);
    }

    for (const uses of weeks.values()) {
      uses.sort((one, other) => other.wh - one.wh || one.slot - other.slot);
      for (const use of uses.slice(0, habit.perWeek)) {
        use.taken.forEach((wh, index) => {
          source.take(use.slot + index, wh);
          curve.wh[use.slot + index]! -= wh;
        });
        add(curve, use.target, slots, use.wh);
        move.found += 1;
        move.wh += use.wh;
      }
    }

    // An estimated day is an average: it holds the same part of a use as the measured ones.
    const usual = move.looked ? move.wh / move.looked : 0;
    for (const day of usual > 0 ? estimated : []) {
      const start = slotAt(original, day.date, habit.from);
      const target = targetOf(original, day.date, habit);
      if (!isKnown(original, target, slots)) continue;
      const from = Math.max(day.from, start - AROUND);
      const to = Math.min(day.to, start + slots + AROUND);
      let above = 0;
      for (let slot = from; slot < to; slot += 1) above += source.above(slot) || 0;
      const part = above > 0 ? Math.min(1, usual / above) : 0;
      for (let slot = from; slot < to; slot += 1) {
        const wh = (source.above(slot) || 0) * part;
        source.take(slot, wh);
        curve.wh[slot]! -= wh;
      }
      add(curve, target, slots, above * part);
      move.estimatedWh += above * part;
    }
    return move;
  });
  return { curve, moves };
}

/** The hour when a use is found on the most days, looking at every half-hour of the clock. */
export function usualStart(curve: Curve, habit: Habit): { from: number; days: number } | undefined {
  const source = new Source(curve);
  const slots = Math.max(1, Math.round(habit.minutes / 30));
  const daysFrom = (from: number, around: number) =>
    curve.days.filter((day) =>
      source.find(slotAt(curve, day.date, from), habit.kwh * 1000, slots, around),
    ).length;
  let best: { from: number; days: number; exact: number } | undefined;
  for (let from = 0; from < DAY_MINUTES; from += 30) {
    // The neighbours of the good hour find as many days: it is the one that needs no shift.
    const [days, exact] = [daysFrom(from, 1), daysFrom(from, 0)];
    if (days > (best?.days ?? 0) || (best && days === best.days && exact > best.exact)) {
      best = { from, days, exact };
    }
  }
  return best && { from: best.from, days: best.days };
}

/** Common sizes, to correct with the ones of the house. */
const USUAL: Record<Kind, Omit<Habit, "id" | "kind" | "from" | "to">> = {
  water: { kwh: 5, minutes: 150, perWeek: 7 },
  car: { kwh: 11, minutes: 180, perWeek: 3 },
  washing: { kwh: 1, minutes: 60, perWeek: 4 },
  other: { kwh: 1, minutes: 60, perWeek: 7 },
};

/** A new habit, at the hour when the curve shows it the most. */
export function newHabit(kind: Kind, id: number, curve: Curve, to: number): Habit {
  const habit: Habit = { id, kind, ...USUAL[kind], from: 19 * 60, to };
  return { ...habit, from: usualStart(curve, habit)?.from ?? habit.from };
}

/** The half-hours whose average power is above the one of the contract. */
export function overloads(curve: Curve, kva: number): number {
  return curve.wh.reduce((count, wh) => count + (wh * 2 > kva * 1000 ? 1 : 0), 0);
}
