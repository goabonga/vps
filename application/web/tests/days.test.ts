// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { between, long, plus, since, weekend } from "../src/days";

describe("days", () => {
  it("goes over the end of a month, of a year and of the summer time", () => {
    expect(plus("2026-12-31", 1)).toBe("2027-01-01");
    expect(plus("2026-03-28", 2)).toBe("2026-03-30");
    expect(between("2026-10-24", "2026-10-26")).toBe(2);
  });

  it.each([
    ["2026-06-02", "2026-06-05", "2026-06-08"], // Tuesday
    ["2026-06-04", "2026-06-05", "2026-06-08"], // Thursday
    ["2026-06-05", "2026-06-05", "2026-06-08"], // Friday
    ["2026-06-07", "2026-06-07", "2026-06-08"], // Sunday: it already started
    ["2026-06-08", "2026-06-08", "2026-06-08"], // Monday: it ends
  ])("gives the weekend of %s, from Friday to Monday", (today, first, last) => {
    expect(weekend(today, 0)).toEqual([first, last]);
  });

  it("gives the next weekend", () => {
    expect(weekend("2026-06-07", 1)).toEqual(["2026-06-12", "2026-06-15"]);
  });

  it("writes the day before the month", () => {
    expect(long("2026-06-05")).toBe("Friday 5 June");
    expect(long("2027-01-01")).toBe("Friday 1 January");
    expect(since("2026-06-04", "2026-06-05")).toBe("since yesterday");
  });
});
