// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { centsOf, day, euros, inDays, span } from "../src/format";

describe("the amounts", () => {
  it("shows integers of cents", () => {
    expect(euros(128457)).toBe("€1,284.57");
    expect(euros(5)).toBe("€0.05");
    expect(euros(-63075)).toBe("−€630.75");
    expect(euros(100_000_000_000)).toBe("€1,000,000,000.00");
  });

  it.each([
    ["1284.57", 128457],
    ["1,284.57", 128457],
    ["1,234", 123400],
    ["1284,57", 128457],
    ["1 284.5 €", 128450],
    ["12", 1200],
    ["0,07", 7],
    ["-3,10", -310],
    // 4.35 * 100 is 434.99999999999994 with fractions.
    ["4,35", 435],
  ])("reads %s", (text, cents) => {
    expect(centsOf(text)).toBe(cents);
  });

  it.each(["", "abc", "1,23,456", "1.234", "1.2.3", "1e3", "12345678901"])("refuses %j", (text) => {
    expect(centsOf(text)).toBeNaN();
  });

  it("reads again every amount that it shows", () => {
    for (let cents = -2_000; cents < 2_000; cents += 7) {
      expect(centsOf(euros(cents))).toBe(cents);
    }
  });
});

describe("the days", () => {
  it("tells them in words", () => {
    expect(day("2027-04-24")).toBe("24 April 2027");
    expect(inDays(0)).toBe("today");
    expect(inDays(1)).toBe("in 1 day");
    expect(inDays(-90)).toBe("3 months ago");
    expect(span(-3653)).toBe("10 years");
  });
});
