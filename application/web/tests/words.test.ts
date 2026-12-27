// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { describe, expect, it } from "vitest";

import { age, headline, heaviest, placeOf, resultOf, story, threshold } from "../src/words";
import { episode, reading, sheet, substance } from "./answers";

describe("resultOf", () => {
  it.each([
    ["0,47", "value", "mg/L", "0.47 mg/L"],
    ["<0,05", "below", "µg/L", "less than 0.05 µg/L"],
    ["<SEUIL", "below", "µg/L", "below an unpublished threshold"],
    [">300", "over", "n/mL", "more than 300 per mL"],
    ["INCOMPT.", "over", "n/(100mL)", "too many to count"],
    ["<1", "below", "n/(100mL)", "less than 1 per 100 mL"],
    ["N.M.", "missing", "mg/L", "not measured"],
    ["TRACES", "found", "µg/L", "traces"],
    ["7,2", "value", "unité pH", "7.2"],
    ["Eau agressive", "text", "SANS OBJET", "corrosive water"],
    ["Eau étrange", "text", "SANS OBJET", "a result in words"],
  ] as const)("writes %s in words", (text, kind, unit, words) => {
    expect(resultOf({ text, kind }, unit)).toBe(words);
  });
});

describe("threshold", () => {
  it("keeps the unit apart, for one end or two", () => {
    expect(threshold("0 n/(100mL)")).toBe("0 per 100 mL");
    expect(threshold("6.5 to 9 unité pH")).toBe("6.5 to 9");
    expect(threshold("200 to 1100 µS/cm")).toBe("200 to 1100 µS/cm");
  });
});

describe("headline", () => {
  it("never says that the water is good", () => {
    const words = headline(sheet());

    expect(words.tone).toBe("quiet");
    expect(words.title).toBe("No limit exceeded in the published results");
    expect(words.detail).toContain("This says nothing of what was not looked for.");
  });

  it("counts a substance once, whatever its number of points", () => {
    const over = substance({ episodes: [episode(), episode({ point: "U1" })] });

    expect(headline(sheet({ substances: [over], outside_limits: 3 })).title).toBe(
      "1 substance above a quality limit in the last published result",
    );
  });

  it("tells apart what came back within the limit", () => {
    const past = substance({ episodes: [episode({ back: "2026-10-09" })] });

    expect(headline(sheet({ substances: [past], outside_limits: 1 })).tone).toBe("past");
  });

  it("keeps the count of the official control when no result explains it", () => {
    expect(headline(sheet({ outside_limits: 1 })).title).toBe(
      "At least one sample did not meet the quality limits",
    );
  });

  it("leaves out what ended before the period, and the references", () => {
    const old = episode({ first: "2024-01-01", last: "2024-02-01", back: "2024-03-01" });
    const reference = episode({ threshold: "reference" });

    expect(headline(sheet({ substances: [substance({ episodes: [old, reference] })] })).tone).toBe(
      "quiet",
    );
  });
});

describe("story", () => {
  it("says since when, and that nothing shows the end", () => {
    expect(story(episode(), "mg/L", sheet())).toBe(
      "Above the limit since 1 September 2026: 2 results, the furthest at 61 mg/L. " +
        "The result before, of 1 August 2026, was within the limit. " +
        "No result published since shows a return below the limit.",
    );
  });

  it("does not claim a start that nothing shows, nor the same tap", () => {
    const words = story(episode({ before: null, count: 1, back: "2026-10-05" }), "mg/L", sheet());

    expect(words).toContain("No older result tells when it started");
    expect(words).toContain("5 October 2026, maybe at another tap");
  });
});

describe("heaviest", () => {
  it("prefers what is above the limit, then a measured value to a bound", () => {
    const within = reading({ text: "4" });
    const bound = reading({ text: "<5", kind: "below" });
    const above = reading({ text: "2", limit: "above" });

    expect(heaviest([bound, within])).toBe(within);
    expect(heaviest([bound, within, above])).toBe(above);
    expect(heaviest([reading({ kind: "missing" })])).toBeUndefined();
  });
});

describe("placeOf", () => {
  it("says which part of the water a plant gives", () => {
    expect(placeOf(sheet().points, "U1")).toBe(
      "upstream, at “USINE”, which gives 30% of the water of the network",
    );
    expect(placeOf(sheet().points, "")).toBe("in the network");
  });
});

describe("age", () => {
  const now = Date.parse("2026-12-24T12:00:00Z");
  it.each([
    ["2026-12-24", "today"],
    ["2026-12-23", "1 day ago"],
    ["2026-10-30", "55 days ago"],
    ["2026-06-30", "5 months ago"],
    ["2023-06-30", "3 years ago"],
  ])("of %s", (day, words) => {
    expect(age(day, now)).toBe(words);
  });
});
