// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { analyse, costsOf } from "../../src/decalage/analyse";
import { coloursOf, energiesIn, secretIn } from "../../src/decalage/client";
import { buildCurve, fillFromDays } from "../../src/decalage/curve";
import type { Habit } from "../../src/decalage/habit";
import { sumOf } from "../../src/decalage/tariff";
import { change, clock, day, duration, fromField, numberIn } from "../../src/decalage/words";
import { curveOf, daily, meterFile } from "./house";
import { reference } from "./reference";

const night = [{ from: 1320, to: 360 }];
const settings = { kva: 6, offPeak: { winter: night, summer: night } };
const prices = reference.grid.powers[1]!;
const washing: Habit = {
  id: 1,
  kind: "washing",
  kwh: 2,
  minutes: 60,
  from: 1140,
  to: 1320,
  perWeek: 7,
};
const evening = (_: string, minute: number) => (minute >= 1140 && minute < 1200 ? 1000 : 0);
const run = (curve: ReturnType<typeof curveOf>, habits = [washing]) =>
  analyse(curve, habits, settings, prices, false, reference);

describe("analyse", () => {
  it("says what one habit changes with each option", () => {
    // Two kWh, on a red day then on a white one.
    const result = run(curveOf("2026-01-12", "2026-01-13", evening));
    const [effect] = result.effects;

    expect(effect!.move.found).toBe(2);
    expect(effect!.saved.base).toBeCloseTo(0);
    expect(effect!.saved.dual).toBeCloseTo(4 * (0.15 - 0.22));
    expect(effect!.saved.tempo).toBeCloseTo(2 * (0.16 - 0.7) + 2 * (0.15 - 0.19));
    expect(result.costs.after.tempo! - result.costs.before.tempo!).toBeCloseTo(
      effect!.saved.tempo!,
    );
    expect(result.redDays).toBe(1);
    expect(result.error).toBeUndefined();
  });

  it("warns when the habits together ask for more than the contract", () => {
    const car: Habit = { ...washing, id: 2, kind: "car", kwh: 5, from: 720 };
    const curve = curveOf("2026-01-12", "2026-01-12", (date, minute) =>
      minute >= 720 && minute < 780 ? 2500 : evening(date, minute),
    );

    expect(run(curve).overloads).toBe(0);
    expect(run(curve, [washing, car]).overloads).toBe(2);
  });

  it("measures how wrong the estimate is, when there is one", () => {
    const files = [
      meterFile("2026-01-12", "2026-01-25", evening),
      daily("2026-01-26", 5, () => 2000),
    ];
    const result = run(fillFromDays(buildCurve(files)));

    expect(result.coverage.estimated).toBe(5 * 48);
    expect(result.error!.dual).toBeCloseTo(0);
  });

  it("keeps months that cost the same, and neither a day nor a half-hour", () => {
    const result = run(curveOf("2026-01-30", "2026-02-02", evening));
    const { summary } = result;

    expect(summary.before.map(({ month }) => month)).toEqual(["2026-01", "2026-02"]);
    const again = costsOf(summary.prices, sumOf(summary.before.map(energiesIn)));
    expect(again.dual).toBeCloseTo(result.costs.before.dual!);
    expect(again.tempo).toBeCloseTo(result.costs.before.tempo!);
    expect(Object.keys(summary.prices)).toEqual(["base", "dual", "tempo"]);
    expect(JSON.stringify(summary)).not.toContain("2026-01-3");
    for (const months of [summary.before, summary.after]) {
      for (const { peak, off, tempo } of months) {
        expect([peak, off, ...tempo].every(Number.isInteger)).toBe(true);
      }
    }
  });
});

describe("the days of Tempo that the api knows", () => {
  it("are blue unless they are listed, and unknown out of the period", () => {
    const colour = coloursOf(reference.tempo);

    expect(
      ["2023-08-31", "2026-01-11", "2026-01-12", "2026-01-13", "2026-12-25"].map(colour),
    ).toEqual([undefined, "blue", "red", "white", undefined]);
  });
});

describe("the link of a summary", () => {
  it("is only followed when it has the shape of a secret", () => {
    const secret = `decalage_${"a".repeat(43)}`;

    expect(secretIn(`#${secret}`)).toBe(secret);
    expect(["", "#", "#files", `#${secret}x`, `#x${secret}`].map(secretIn)).toEqual(
      Array(5).fill(undefined),
    );
  });
});

describe("the words", () => {
  it("are written in English, and numbers are read in both forms", () => {
    expect([day("2026-08-01"), day("2026-08-11")]).toEqual(["1 August 2026", "11 August 2026"]);
    expect([0, 90, 1320].map(clock)).toEqual(["00:00", "01:30", "22:00"]);
    expect([-12.4, 0.2, 3].map((one) => change(one))).toEqual(["−€12", "€0", "+€3"]);
    expect(fromField(clock(1325))).toBe(1325);
    expect(fromField("")).toBeUndefined();
    expect([30, 60, 150].map(duration)).toEqual(["30 min", "1 h", "2 h 30 min"]);
    expect(["0.2142", "0,2142", " 5 ", "", "1.2.3", "-1", "1e3"].map(numberIn)).toEqual([
      0.2142,
      0.2142,
      5,
      NaN,
      NaN,
      NaN,
      NaN,
    ]);
  });
});
