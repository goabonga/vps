// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import {
  type Colours,
  type OffPeak,
  type Prices,
  calendarOf,
  costOf,
  energiesOf,
  evenShare,
  lengthOf,
  sumOf,
} from "../../src/decalage/tariff";
import { type House, curveOf } from "./house";

const NIGHT: OffPeak = {
  winter: [{ from: 22 * 60, to: 6 * 60 }],
  summer: [{ from: 22 * 60, to: 6 * 60 }],
};
const blue: Colours = () => "blue";
const PRICES: Prices = {
  base: { subscription: 365, kwh: 0.2 },
  dual: { subscription: 730, peak: 0.25, off: 0.15 },
  tempo: { subscription: 365, kwh: [0.16, 0.13, 0.19, 0.15, 0.7, 0.16] },
};

function energies(first: string, last: string, house: House, offPeak = NIGHT, colours = blue) {
  const curve = curveOf(first, last, house);
  return sumOf(energiesOf(curve, calendarOf(curve, offPeak, colours)).values());
}

describe("the off-peak hours", () => {
  it("go over midnight", () => {
    const one = energies("2026-01-12", "2026-01-12", () => 100);

    expect([one.off, one.peak]).toEqual([1600, 3200]);
  });

  it.each([
    ["2026-03-29", 7, 16],
    ["2026-10-25", 9, 16],
  ])("lose or win an hour of the night of %s", (date, night, day) => {
    const one = energies(date, date, () => 500);

    expect([one.off / 1000, one.peak / 1000]).toEqual([night, day]);
  });

  it("may start in the middle of a half-hour", () => {
    const offPeak = { ...NIGHT, winter: [{ from: 12 * 60 + 10, to: 12 * 60 + 40 }] };
    const only = (at: number) =>
      energies("2026-01-12", "2026-01-12", (_, minute) => (minute === at ? 300 : 0), offPeak);

    expect([only(720).off, only(720).peak].map(Math.round)).toEqual([200, 100]);
    expect(only(750).off).toBeCloseTo(100);
  });

  it("are not the same in summer, from the 1st of April to the 31st of October", () => {
    const offPeak: OffPeak = {
      winter: [{ from: 0, to: 480 }],
      summer: [
        { from: 660, to: 1020 },
        { from: 0, to: 120 },
      ],
    };
    const noon: House = (_, minute) => (minute === 720 ? 1000 : 0);
    const part = (date: string) => energies(date, date, noon, offPeak).off;

    expect(["2026-03-31", "2026-04-01", "2026-10-31", "2026-11-01"].map(part)).toEqual([
      0, 1000, 1000, 0,
    ]);
    expect([lengthOf(offPeak.winter), lengthOf(offPeak.summer), lengthOf(NIGHT.winter)]).toEqual([
      480, 480, 480,
    ]);
  });
});

describe("the days of Tempo", () => {
  const colours: Colours = (date) => (date === "2026-01-13" ? "red" : "white");
  const at =
    (day: string, time: number): House =>
    (date, minute) =>
      date === day && minute === time ? 1000 : 0;
  const place = (day: string, time: number) =>
    energies("2026-01-12", "2026-01-15", at(day, time), NIGHT, colours).tempo.indexOf(1000);

  it("start at six in the morning, and end at six on the next day", () => {
    expect(place("2026-01-13", 330)).toBe(3); // the night of the white day before
    expect(place("2026-01-13", 360)).toBe(4); // red, peak hours
    expect(place("2026-01-13", 1290)).toBe(4);
    expect(place("2026-01-13", 1320)).toBe(5); // red, off-peak hours
    expect(place("2026-01-14", 330)).toBe(5);
    expect(place("2026-01-14", 360)).toBe(2);
  });

  it("without a known colour count for no option", () => {
    const one = energies(
      "2026-01-12",
      "2026-01-13",
      () => 100,
      NIGHT,
      (date) => (date <= "2026-01-12" ? "blue" : undefined),
    );

    expect(one.slots).toBe(48 + 12);
    expect(one.total).toBe(6000);
  });
});

describe("the cost", () => {
  it("is the energy, and the subscription of the time that is known", () => {
    const one = energies("2026-01-12", "2026-01-13", (date) =>
      date === "2026-01-12" ? 250 : null,
    );

    // One day: 12 kWh, of which 4 in the night, and one euro of subscription.
    expect(costOf("base", PRICES, one)).toBeCloseTo(1 + 12 * 0.2);
    expect(costOf("dual", PRICES, one)).toBeCloseTo(2 + 8 * 0.25 + 4 * 0.15);
    expect(costOf("tempo", PRICES, one)).toBeCloseTo(1 + 8 * 0.16 + 4 * 0.13);
  });

  it("is not given for an option that the house cannot have", () => {
    const one = energies("2026-01-12", "2026-01-12", () => 250);

    expect(costOf("base", { ...PRICES, base: null }, one)).toBeNull();
    expect(costOf("tempo", { ...PRICES, tempo: null }, one)).toBeNull();
  });

  it("is the same with the off-peak hours and without them at the even share", () => {
    const one = energies("2026-01-12", "2026-01-12", () => 250);
    const near = { ...PRICES, dual: { ...PRICES.dual, subscription: 400 } };
    const share = evenShare(near, one)!;
    const even = { ...one, off: one.total * share, peak: one.total * (1 - share) };

    expect(costOf("dual", near, even)).toBeCloseTo(costOf("base", near, even)!);
    const same = { ...PRICES, dual: { ...PRICES.dual, off: 0.25 } };
    expect(evenShare(same, one)).toBeNull();
    expect(evenShare(PRICES, one)).toBeNull();
  });

  it("adds up the months, each with its own energy", () => {
    const curve = curveOf("2026-01-31", "2026-02-01", (date) => (date < "2026-02" ? 100 : 200));
    const months = energiesOf(curve, calendarOf(curve, NIGHT, blue));

    expect([...months].map(([month, one]) => [month, one.total])).toEqual([
      ["2026-01", 4800],
      ["2026-02", 9600],
    ]);
  });
});
