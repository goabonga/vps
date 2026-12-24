// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { readRoute } from "../src/route";
import { rowsOf } from "../src/rows";
import { SAMPLE } from "../src/sample";

describe("rowsOf", () => {
  it("puts the oldest check first, and what is still there before what is gone", () => {
    const { checks, rows } = rowsOf(SAMPLE);

    expect(checks[0]?.version).toBe("2.3");
    expect(rows.map((row) => [row.code, row.count, row.gone])).toEqual([
      ["RV-FACE-BT-115", 3, ""],
      ["BR-CO-14", 3, "2.5"],
      ["BR-CO-15", 3, "2.5"],
      ["RV-MENTION", 6, "2.5"],
      ["RV-ADDRESS", 3, "2.4"],
    ]);
  });

  it("does not call a fault gone when only the invoice changed", () => {
    const [one, two] = SAMPLE.checks.slice(4, 6);
    const { rows } = rowsOf({ ...SAMPLE, checks: [one!, two!] });

    expect(rows.find((row) => row.code === "BR-CO-14")?.gone).toBe("");
  });
});

describe("readRoute", () => {
  it.each([
    ["", { page: "home" }],
    ["#/log/recto_key_a", { page: "log", key: "recto_key_a" }],
    ["#/log/", { page: "home" }],
    ["#/sample-log", { page: "sample" }],
    ["#/other", { page: "home" }],
  ])("reads %s", (hash, route) => {
    expect(readRoute(hash)).toEqual(route);
  });
});
