// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import {
  between,
  dayFrom,
  dayAndMonth,
  isDay,
  mondayOf,
  nextSeason,
  numberOf,
  range,
  told,
} from "../src/weeks";

describe("the weeks", () => {
  it("start on a Monday", () => {
    expect(mondayOf("2027-07-05")).toBe("2027-07-05");
    expect(mondayOf("2027-07-11")).toBe("2027-07-05");
    expect(mondayOf("2027-01-01")).toBe("2026-12-28");
  });

  it("have the number that calendars print", () => {
    expect(numberOf("2027-07-05")).toBe(27);
    expect(numberOf("2026-12-28")).toBe(53);
    expect(numberOf("2027-01-04")).toBe(1);
  });

  it("are counted over the change of the hour", () => {
    expect(between("2027-03-22", "2027-04-05")).toBe(2);
    expect(range("2027-10-18", "2027-11-01")).toEqual(["2027-10-18", "2027-10-25", "2027-11-01"]);
  });

  it("are told together when they follow each other", () => {
    expect(told(["2027-08-02", "2027-08-09", "2027-08-16", "2027-08-30"])).toBe("W31 to W33, W35");
    expect(told([])).toBe("");
  });

  it("refuse what is not a day", () => {
    expect(isDay("2027-13-01")).toBe(false);
    expect(isDay("0027-01-01")).toBe(false);
  });
});

describe("a day of every year", () => {
  it("is read and written with the day first", () => {
    expect(dayAndMonth("03-15")).toBe("15/03");
    expect(dayFrom("15/3")).toBe("03-15");
    expect(dayFrom(" 1.12 ")).toBe("12-01");
  });

  it.each(["", "31/02", "29/02", "15", "3/15", "a/b"])("is not %j", (text) =>
    expect(dayFrom(text)).toBeUndefined(),
  );
});

describe("the season proposed to a new plan", () => {
  it("is the one of the year until the summer, then the next one", () => {
    expect(nextSeason(new Date("2027-02-01")).first).toBe("2027-05-10");
    expect(nextSeason(new Date("2027-12-24")).first).toBe("2028-05-08");
  });
});
