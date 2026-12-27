// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { buildCurve, fillFromDays } from "../../src/decalage/curve";
import { type Habit, moveHabits, overloads, usualStart } from "../../src/decalage/habit";
import { weekday } from "../../src/decalage/time";
import { type House, curveOf, daily, meterFile, sum } from "./house";

const WASHING: Habit = {
  id: 1,
  kind: "washing",
  kwh: 2,
  minutes: 60,
  from: 19 * 60,
  to: 23 * 60,
  perWeek: 7,
};
/** A house that uses 100 Wh each half-hour, and a machine that starts at a given time. */
const machine =
  (start: number, on: (date: string) => boolean = () => true): House =>
  (date, minute) =>
    100 + (on(date) && minute >= start && minute < start + 60 ? 1000 : 0);

const at = (curve: { wh: Float64Array }, day: number, minute: number) =>
  Math.round(curve.wh[day * 48 + minute / 30]!);

describe("moveHabits", () => {
  it("moves the energy, and neither makes nor loses any", () => {
    const before = curveOf("2026-01-12", "2026-01-13", machine(1140));
    const { curve, moves } = moveHabits(before, [WASHING]);

    expect(sum(curve.wh)).toBeCloseTo(sum(before.wh));
    expect([1140, 1170, 1380, 1410].map((minute) => at(curve, 0, minute))).toEqual([
      100, 100, 1100, 1100,
    ]);
    expect(moves[0]).toMatchObject({ found: 2, looked: 2, wh: 4000, estimatedWh: 0 });
    expect(at(before, 0, 1140)).toBe(1100);
  });

  it("finds a use that started up to an hour and a half away", () => {
    const starts = new Map([
      ["2026-01-12", 1050],
      ["2026-01-13", 1230],
      ["2026-01-14", 1260],
    ]);
    const before = curveOf("2026-01-12", "2026-01-14", (date, minute) =>
      machine(starts.get(date)!)(date, minute),
    );

    expect(moveHabits(before, [WASHING]).moves[0]).toMatchObject({ found: 2, looked: 3 });
  });

  it("moves nothing on a day when the appliance did not run", () => {
    const before = curveOf("2026-01-12", "2026-01-12", () => 400);
    const { curve, moves } = moveHabits(before, [WASHING]);

    expect(moves[0]!.found).toBe(0);
    expect(curve.wh).toEqual(before.wh);
  });

  it("does not look for it where the meter measured nothing", () => {
    const before = curveOf("2026-01-12", "2026-01-13", (date, minute) =>
      date === "2026-01-12" && minute === 1170 ? null : machine(1140)(date, minute),
    );

    expect(moveHabits(before, [WASHING]).moves[0]).toMatchObject({ found: 1, looked: 1 });
  });

  it("keeps to the number of uses of a week", () => {
    const before = curveOf("2026-01-12", "2026-01-25", machine(1140));

    expect(moveHabits(before, [{ ...WASHING, perWeek: 3 }]).moves[0]!.found).toBe(6);
  });

  it("waits for the next day when the new hour is much earlier", () => {
    const before = curveOf(
      "2026-01-12",
      "2026-01-14",
      machine(1140, (date) => date === "2026-01-13"),
    );
    const noon = moveHabits(before, [{ ...WASHING, to: 13 * 60 }]).curve;
    const sooner = moveHabits(before, [{ ...WASHING, to: 17 * 60 }]).curve;

    expect([at(noon, 1, 780), at(noon, 2, 780)]).toEqual([100, 1100]);
    expect(at(sooner, 1, 1020)).toBe(1100);
  });

  it("never moves the same energy twice", () => {
    const before = curveOf("2026-01-12", "2026-01-12", machine(1140));
    const { curve, moves } = moveHabits(before, [WASHING, { ...WASHING, id: 2, to: 1320 }]);

    expect(moves.map(({ found }) => found)).toEqual([1, 0]);
    expect(sum(curve.wh)).toBeCloseTo(sum(before.wh));
  });

  it("starts at the real hour on the days when the clocks change", () => {
    for (const date of ["2026-03-29", "2026-10-25"]) {
      const before = curveOf(date, date, machine(1140));
      const { curve } = moveHabits(before, [WASHING]);

      expect(curve.wh.at(-1)).toBeCloseTo(1100);
      expect(curve.wh.at(-2)).toBeCloseTo(1100);
    }
  });

  it("moves an average part of the days that are estimated", () => {
    const week = (date: string) => weekday(date) < 5;
    const before = fillFromDays(
      buildCurve([
        meterFile("2026-01-12", "2026-01-16", machine(1140, week)),
        daily("2026-01-19", 5, () => 6800),
      ]),
    );
    const { curve, moves } = moveHabits(before, [WASHING]);

    expect(moves[0]!.wh).toBeCloseTo(10_000);
    expect(moves[0]!.estimatedWh).toBeCloseTo(10_000);
    expect(sum(curve.wh)).toBeCloseTo(sum(before.wh));
    expect(at(curve, 7, 1380)).toBeGreaterThan(1000);
  });
});

it("finds the hour of a habit in the curve", () => {
  const curve = curveOf("2026-01-12", "2026-01-18", machine(1020));

  expect(usualStart(curve, WASHING)).toEqual({ from: 1020, days: 7 });
  expect(usualStart(curve, { ...WASHING, kwh: 9 })).toBeUndefined();
});

it("counts the half-hours above the power of the contract", () => {
  const curve = curveOf("2026-01-12", "2026-01-12", (_, minute) => (minute < 60 ? 3100 : 3000));

  expect(overloads(curve, 6)).toBe(2);
});
