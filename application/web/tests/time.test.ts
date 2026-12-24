// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { dayName, dayOf, dayStart, duration, hours, minutes, moment } from "../src/time";

describe("the hours of an event", () => {
  it("do not depend on the time zone of the device", () => {
    expect(moment(minutes("2027-06-12T18:30"))).toBe("2027-06-12T18:30");
    expect(hours({ starts_at: "2027-06-12T18:30", ends_at: "2027-06-13T00:00" })).toBe(
      "18:30 – 00:00",
    );
  });

  it("belong to the evening before until 6 in the morning", () => {
    const evening = dayOf(minutes("2027-06-12T22:00"));

    expect(dayOf(minutes("2027-06-13T05:59"))).toBe(evening);
    expect(dayOf(minutes("2027-06-13T06:00"))).toBe(evening + 1);
    expect(moment(dayStart(evening))).toBe("2027-06-12T06:00");
    expect(dayName(evening)).toBe("Saturday 12 June");
  });

  it("are counted in words", () => {
    expect([45, 60, 95].map(duration)).toEqual(["45 min", "1 h", "1 h 35 min"]);
  });
});
