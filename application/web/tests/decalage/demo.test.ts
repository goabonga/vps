// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { buildCurve, coverageOf, fillFromDays, rehearse } from "../../src/decalage/curve";
import { DEMO_HABITS, FIRST, LAST, demoFiles } from "../../src/decalage/demo";
import { moveHabits, overloads } from "../../src/decalage/habit";
import { readMeterFile } from "../../src/decalage/meter";
import { calendarOf, energiesOf, sumOf } from "../../src/decalage/tariff";
import { sum } from "./house";

async function open(kind: "year" | "five") {
  const files = [];
  for (const { text } of demoFiles(kind)) {
    files.push(await readMeterFile(new TextEncoder().encode(text) as Uint8Array<ArrayBuffer>));
  }
  return fillFromDays(buildCurve(files));
}
const night = [{ from: 1320, to: 360 }];
const offPeak = { winter: night, summer: night };

describe("the invented house", () => {
  it("is a year of half-hours, with a few holes", async () => {
    const curve = await open("year");
    const coverage = coverageOf(curve);

    expect(coverage).toMatchObject({ first: FIRST, last: LAST, slots: 365 * 48, estimated: 0 });
    expect(coverage.missing).toBeGreaterThan(48);
    expect(coverage.missing).toBeLessThan(200);
    expect(curve.conflicts).toBe(0);
  });

  it("shows its three habits, that can move without cutting the power", async () => {
    const curve = await open("year");
    const { curve: moved, moves } = moveHabits(curve, DEMO_HABITS);

    for (const { found, looked } of moves) {
      expect(looked).toBeGreaterThan(355);
      expect(found).toBeGreaterThan(180);
    }
    expect(sum(moved.wh)).toBeCloseTo(sum(curve.wh), 3);
    expect(overloads(curve, 9)).toBe(0);
    expect(overloads(moved, 9)).toBe(0);
  });

  it("costs nearly the same from five files as from the whole year", async () => {
    const [year, five] = [await open("year"), await open("five")];
    const part = (curve: typeof year) => {
      const all = sumOf(
        energiesOf(
          curve,
          calendarOf(curve, offPeak, () => "blue"),
        ).values(),
      );
      return all.off / all.total;
    };

    expect(coverageOf(five).estimated).toBeGreaterThan(330 * 48);
    expect(sum(five.wh) / sum(year.wh)).toBeCloseTo(1, 1);
    expect(Math.abs(part(five) - part(year))).toBeLessThan(0.03);
    expect(rehearse(five)).toBeDefined();
  });
});
