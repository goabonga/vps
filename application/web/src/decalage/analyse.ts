// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Everything that the page shows, from the curve and what the user says. */

import { coloursOf, type Reference, type Summary, summaryOf } from "./client";
import { type Coverage, type Curve, coverageOf, rehearse } from "./curve";
import { type Habit, type Move, moveHabits, overloads } from "./habit";
import {
  type Energies,
  OPTIONS,
  type OffPeak,
  type Option,
  type Prices,
  calendarOf,
  costOf,
  energiesOf,
  sumOf,
} from "./tariff";

export interface Settings {
  kva: number;
  offPeak: OffPeak;
}

export type Costs = Record<Option, number | null>;

export interface Effect {
  habit: Habit;
  move: Move;
  /** What each option costs more, or less, when only this habit moves. */
  saved: Costs;
}

export interface Result {
  coverage: Coverage;
  before: Energies;
  after: Energies;
  costs: { before: Costs; after: Costs };
  effects: Effect[];
  /** The half-hours above the power of the contract, that were not before the moves. */
  overloads: number;
  redDays: number;
  /** How far the estimate was, in parts of one, when the hours of the measured days were hidden. */
  error?: Costs;
  summary: Summary;
}

export function costsOf(prices: Prices, energies: Energies): Costs {
  return Object.fromEntries(
    OPTIONS.map((option) => [option, costOf(option, prices, energies)]),
  ) as Costs;
}

function compare(costs: Costs, others: Costs, how: (one: number, other: number) => number): Costs {
  return Object.fromEntries(
    OPTIONS.map((option) => {
      const [one, other] = [costs[option], others[option]];
      return [option, one === null || other === null ? null : how(one, other)];
    }),
  ) as Costs;
}

export function analyse(
  curve: Curve,
  habits: Habit[],
  { kva, offPeak }: Settings,
  prices: Prices,
  edited: boolean,
  reference: Reference,
): Result {
  const colours = coloursOf(reference.tempo);
  const calendar = calendarOf(curve, offPeak, colours);
  const monthly = (one: Curve) => energiesOf(one, calendar);
  const whole = (one: Curve) => sumOf(monthly(one).values());

  const monthsBefore = monthly(curve);
  const before = sumOf(monthsBefore.values());
  const costs = costsOf(prices, before);
  const all = moveHabits(curve, habits);
  const monthsAfter = monthly(all.curve);
  const after = sumOf(monthsAfter.values());
  const effects = habits.map((habit) => {
    const { curve: moved, moves } = moveHabits(curve, [habit]);
    const alone = costsOf(prices, whole(moved));
    return { habit, move: moves[0]!, saved: compare(alone, costs, (one, other) => one - other) };
  });

  const coverage = coverageOf(curve);
  let error: Costs | undefined;
  const trial = coverage.estimated ? rehearse(curve) : undefined;
  if (trial) {
    const [real, guessed] = [trial.real, trial.guessed].map((one) => costsOf(prices, whole(one)));
    error = compare(guessed!, real!, (one, other) => (other ? one / other - 1 : 0));
  }

  const settings = { kva, offPeak, prices, grid: reference.grid.applies_from, edited };
  const kept = effects.map(({ habit, move }) => {
    const { kind, kwh, minutes, from, to, perWeek: per_week } = habit;
    return { kind, kwh, minutes, from, to, per_week, found: move.found, looked: move.looked };
  });
  return {
    coverage,
    before,
    after,
    costs: { before: costs, after: costsOf(prices, after) },
    effects,
    overloads: Math.max(0, overloads(all.curve, kva) - overloads(curve, kva)),
    redDays: curve.days.filter(
      (day) => colours(day.date) === "red" && !Number.isNaN(curve.wh[day.from + 24]),
    ).length,
    error,
    summary: summaryOf(monthsBefore, monthsAfter, settings, kept),
  };
}
