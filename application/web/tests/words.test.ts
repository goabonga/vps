// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { calendarOf } from "../src/calendar";
import { readRoute } from "../src/route";
import { gathered, hasQuote, sentence } from "../src/words";
import { finding, notice } from "./data";

describe("the sentences", () => {
  it.each([
    [finding("size-heavy", "ask", { amount: 275000, share: 57, months: 0 }), "€275,000: 57% of"],
    [
      finding("size", "ok", { amount: 360000, yearly: 120000, months: 36, share: 25 }),
      "€360,000 over 36 months, so €120,000 a year: 25%",
    ],
    [finding("place-site", "ok", { kilometres: 0 }), "in your town"],
    [finding("place-site", "out", { kilometres: 42, radius: 35 }), "you stop at 35 km"],
    [finding("deadline", "ask", { days: 5 }), "Only 5 days are left"],
    [finding("a-code-of-tomorrow", "note"), "a-code-of-tomorrow"],
  ])("%o", (one, expected) => {
    expect(sentence(one)).toContain(expected);
  });

  it("say once that several lots name the trade", () => {
    const lots = ["7", "8", "10"].map((lot) => finding("trade-named", "ok", { lot }));
    const all = gathered([...lots, finding("deadline", "ok", { days: 9 })]);

    expect(all.map(sentence)).toEqual([
      "Lots 7, 8 and 10 name your trade.",
      "9 days are left to answer.",
    ]);
  });

  it("show the words of the buyer only when they add something", () => {
    expect(hasQuote(finding("visit", "note", {}, "Visite obligatoire"))).toBe(true);
    expect(hasQuote(finding("trade-named", "ok", {}, "Plomberie"))).toBe(false);
  });
});

describe("the calendar", () => {
  it("holds the deadline, whatever the title says", () => {
    const title = "Rénovation, phase 1; BEGIN:VEVENT\nDTSTART:19700101 " + "é".repeat(60);
    const text = calendarOf(notice("27-1", { title }), new Date("2027-01-04T09:00:00Z"));
    const lines = text.split("\r\n");

    expect(lines).toContain("DTEND:20270129T110000Z");
    expect(lines.filter((line) => line.startsWith("BEGIN:VEVENT"))).toHaveLength(1);
    expect(lines.filter((line) => line.startsWith("DTSTART"))).toHaveLength(1);
    expect(text).toContain("Rénovation\\, phase 1\\; BEGIN:VEVENT\\nDTSTART");
    const sizes = lines.map((line) => new TextEncoder().encode(line).length);
    expect(Math.max(...sizes)).toBeLessThanOrEqual(75);
  });
});

describe("the address", () => {
  it.each([
    ["", { page: "home" }],
    ["#example", { page: "example" }],
    [`#veillee_${"a".repeat(43)}`, { page: "space", key: `veillee_${"a".repeat(43)}` }],
    ["#veillee_<script>", { page: "home" }],
  ])("%s", (hash, route) => {
    expect(readRoute(hash)).toEqual(route);
  });
});
