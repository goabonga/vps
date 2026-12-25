// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import {
  buildCurve,
  coverageOf,
  energyOf,
  fillFromDays,
  profileFor,
  rehearse,
} from "../../src/decalage/curve";
import type { MeterFile, Reading } from "../../src/decalage/meter";
import { MINUTE, weekday } from "../../src/decalage/time";
import { curveOf, daily, meterFile, sum } from "./house";

const utc = (text: string) => Date.parse(text);
const file = (...readings: Reading[]): MeterFile => ({
  meter: "",
  readings,
  days: new Map(),
  missing: 0,
});
const reading = (time: string, minutes: number, wh: number): Reading => {
  const start = utc(`2026-01-12T${time}Z`);
  return { start, end: start + minutes * MINUTE, wh };
};

describe("buildCurve", () => {
  it.each([
    ["2026-03-29", 46],
    ["2026-10-25", 50],
    ["2026-07-14", 48],
  ])("counts the half-hours of %s: %i", (date, slots) => {
    const curve = curveOf(date, date, () => 100);

    expect(curve.days).toEqual([{ date, from: 0, to: slots, complete: true, total: undefined }]);
    expect(sum(curve.wh)).toBe(slots * 100);
  });

  it("shares an hour between two half-hours, and gathers three times ten minutes", () => {
    const short = [0, 10, 20].map((minute) => reading(`12:${minute || "00"}`, 10, 7));
    const curve = buildCurve([file(reading("10:00", 60, 300), ...short)]);
    const known = [...curve.wh].filter((wh) => !Number.isNaN(wh));

    expect(known[0]).toBe(150);
    expect(known[1]).toBe(150);
    expect(known[2]).toBeCloseTo(21);
    expect(known).toHaveLength(3);
  });

  it("does not guess the rest of a half-hour that is only measured in part", () => {
    const curve = buildCurve([file(reading("10:00", 10, 5), reading("11:00", 30, 5))]);

    expect(coverageOf(curve)).toMatchObject({ slots: 48, measured: 1, missing: 47 });
  });

  it("counts once what is in two files, and says when they do not agree", () => {
    const [one, two] = [reading("10:00", 30, 500), reading("10:30", 30, 100)];
    const curve = buildCurve([file(one, two), file(one, { ...two, wh: 300 })]);

    expect(sum(curve.wh)).toBe(800);
    expect(curve.conflicts).toBe(1);
  });

  it("refuses the files of two meters", () => {
    const files = ["10000000000000", "20000000000000"].map((meter) => ({
      ...file(reading("10:00", 30, 500)),
      meter,
    }));

    expect(() => buildCurve(files)).toThrow("several_meters");
  });

  it("only keeps the last year", () => {
    const curve = curveOf("2025-01-01", "2026-06-30", () => 1);

    expect(curve.days).toHaveLength(365);
    expect(coverageOf(curve)).toMatchObject({ first: "2025-07-01", last: "2026-06-30" });
  });

  it("compares the measured energy with the one of the days", () => {
    const house = meterFile("2026-01-12", "2026-01-13", () => 101);
    const curve = buildCurve([house, daily("2026-01-12", 2, () => 4800)]);

    expect(curve.drift).toBeCloseTo(0.01);
  });
});

/** Ten kWh in the evening of the week, and in the morning of the weekend. */
const evening = (date: string, minute: number) =>
  (weekday(date) < 5 ? minute >= 1200 && minute < 1320 : minute >= 480 && minute < 600) ? 2500 : 0;

describe("the days whose energy is the only thing known", () => {
  it("keeps their exact energy, spread as the days of the same kind", () => {
    const measured = meterFile("2026-01-05", "2026-01-18", evening);
    const curve = fillFromDays(buildCurve([measured, daily("2026-01-19", 7, () => 6000)]));
    const monday = curve.days.find(({ date }) => date === "2026-01-19")!;
    const sunday = curve.days.find(({ date }) => date === "2026-01-25")!;

    expect(energyOf(curve, monday)).toBeCloseTo(6000);
    expect(sum(curve.wh.slice(monday.from + 40, monday.from + 44))).toBeCloseTo(6000);
    expect(sum(curve.wh.slice(sunday.from + 16, sunday.from + 20))).toBeCloseTo(6000);
    expect(coverageOf(curve)).toMatchObject({ measured: 14 * 48, estimated: 7 * 48, missing: 0 });
  });

  it("only completes the half-hours that are missing in a day", () => {
    const measured = meterFile("2026-01-05", "2026-01-19", (date, minute) =>
      date === "2026-01-19" && minute >= 1260 ? null : 100,
    );
    const curve = fillFromDays(buildCurve([measured, daily("2026-01-19", 1, () => 5400)]));
    const monday = curve.days.at(-1)!;

    expect(curve.wh[monday.from]).toBe(100);
    expect(curve.wh[monday.to - 1]).toBeCloseTo((5400 - 4200) / 6);
    expect(sum(curve.estimated)).toBe(6);
  });

  it("gives its energy to a day of 23 hours", () => {
    const measured = meterFile("2026-03-15", "2026-03-28", () => 100);
    const curve = fillFromDays(buildCurve([measured, daily("2026-03-29", 1, () => 4600)]));

    expect(curve.wh.at(-1)).toBeCloseTo(100);
    expect(energyOf(curve, curve.days.at(-1)!)).toBeCloseTo(4600);
  });

  it("says nothing of the hours when too few days are measured", () => {
    const curve = buildCurve([
      meterFile("2026-01-05", "2026-01-06", evening),
      daily("2026-01-07", 30, () => 6000),
    ]);

    expect(coverageOf(fillFromDays(curve)).estimated).toBe(0);
  });

  it("looks at the nearest days of the year, across the new year", () => {
    const winter = meterFile("2026-01-05", "2026-01-18", () => 100);
    const summer = meterFile("2026-07-06", "2026-07-19", (_, minute) => (minute < 60 ? 100 : 0));
    const curve = buildCurve([winter, summer]);

    expect(profileFor(curve, "2025-12-28")![0]).toBeCloseTo(1 / 48);
    expect(profileFor(curve, "2026-07-29")![0]).toBeCloseTo(1 / 2);
  });
});

describe("rehearse", () => {
  it("hides the days that are measured, and finds a regular house again", () => {
    const { real, guessed } = rehearse(curveOf("2026-01-05", "2026-02-01", evening))!;

    expect(sum(guessed.wh)).toBeCloseTo(sum(real.wh));
    real.wh.forEach((wh, slot) => expect(guessed.wh[slot]).toBeCloseTo(wh));
  });

  it("has nothing to compare with when only one week is known", () => {
    expect(rehearse(curveOf("2026-01-05", "2026-01-11", evening))).toBeUndefined();
  });
});
