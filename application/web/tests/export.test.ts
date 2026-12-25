// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { coverage, sort, toCsv, toText } from "../src/export";
import { site } from "./site";

describe("the state of the work", () => {
  it("does not say that a fault is corrected while a question is open", () => {
    expect(sort(site).fixed.map((one) => one.number)).toEqual([4]);
    expect(sort(site).questions.map((one) => one.number)).toEqual([6]);
  });

  it("counts the criteria that no tool was about", () => {
    const { touched, untouched } = coverage(site);

    expect(touched).toEqual(["1.1", "6.2"]);
    expect(untouched).toHaveLength(104);
  });

  it("is a text that promises nothing", () => {
    const text = toText(site, "2026-12-24T09:00:00Z");

    expect(text).toContain("# The shop: state of the accessibility work on 24 December 2026");
    expect(text).toContain("It is not an audit, nor an accessibility statement");
    expect(text).toContain("- F-1 Link without a name (RGAA 6.2), in a.more, 3 pages.");
    expect(text).toContain("F-6 may be the same fault as F-5");
    expect(text).toContain("F-4 Image without a text alternative. The page has nothing left");
    expect(text).toContain("F-8 Content outside the areas of the page. Measured by hand");
  });

  it("is a spreadsheet that runs nothing", () => {
    const csv = toCsv(site);

    expect(csv.split("\r\n")).toHaveLength(site.faults.length + 2);
    expect(csv).toContain(`"'=The reading order is wrong"`);
  });
});
