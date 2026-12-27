// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import {
  HOUR,
  MINUTE,
  addDays,
  clockChanges,
  dayBounds,
  daysBetween,
  instantsOf,
  offsetAt,
  wallAt,
  weekday,
} from "../../src/decalage/time";

const utc = (text: string) => Date.parse(text);

describe("the legal time", () => {
  it("agrees with the time zone data of the browser, hour by hour for ten years", () => {
    const format = new Intl.DateTimeFormat("sv-SE", {
      timeZone: "Europe/Paris",
      dateStyle: "short",
      timeStyle: "short",
    });
    const wrong = [];
    for (
      let instant = utc("2020-01-01T00:30Z");
      instant < utc("2030-01-01T00:00Z");
      instant += HOUR
    ) {
      const { date, minute } = wallAt(instant);
      const hour = String(Math.floor(minute / 60)).padStart(2, "0");
      const text = `${date} ${hour}:${String(minute % 60).padStart(2, "0")}`;
      if (format.format(instant) !== text) wrong.push([text, format.format(instant)]);
    }
    expect(wrong).toEqual([]);
  });

  it("changes on the last Sundays of March and of October, at 1:00 UTC", () => {
    expect(clockChanges(2026)).toEqual([utc("2026-03-29T01:00Z"), utc("2026-10-25T01:00Z")]);
    expect(offsetAt(utc("2026-03-29T00:59Z"))).toBe(60);
    expect(offsetAt(utc("2026-03-29T01:00Z"))).toBe(120);
    expect(offsetAt(utc("2026-10-25T00:59Z"))).toBe(120);
    expect(offsetAt(utc("2026-10-25T01:00Z"))).toBe(60);
  });

  it("finds the two 2:30 of October", () => {
    expect(instantsOf("2026-10-25", 150)).toEqual([
      utc("2026-10-25T00:30Z"),
      utc("2026-10-25T01:30Z"),
    ]);
  });

  it("goes on counting through the hour that March skips", () => {
    expect(instantsOf("2026-03-29", 120)).toEqual([utc("2026-03-29T01:00Z")]);
    expect(wallAt(utc("2026-03-29T01:00Z"))).toEqual({ date: "2026-03-29", minute: 180 });
  });

  it.each([
    ["2026-03-29", 23],
    ["2026-10-25", 25],
    ["2026-07-14", 24],
  ])("gives %s its %i hours", (date, hours) => {
    const [start, end] = dayBounds(date);
    expect((end - start) / HOUR).toBe(hours);
    expect(wallAt(start)).toEqual({ date, minute: 0 });
    expect(wallAt(end - MINUTE)).toEqual({ date, minute: 1439 });
  });

  it("counts the days on the calendar", () => {
    expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
    expect(daysBetween("2026-03-28", "2026-03-30")).toBe(2);
    expect([weekday("2026-12-21"), weekday("2026-12-27")]).toEqual([0, 6]);
  });
});
