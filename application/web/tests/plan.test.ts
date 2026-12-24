// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { free, planOf, reach, seatsOf } from "../src/plan";
import { event } from "./event";

const plan = planOf(event());

describe("seatsOf", () => {
  it("does not count the absent", () => {
    const shift = plan.shifts.get("bar")!;

    expect(free(shift, seatsOf(plan).get("bar")!)).toBe(1);
  });
});

describe("reach", () => {
  it.each([
    ["06 39 98 00 01", { phone: "0639980001" }],
    ["+33 (0)6.39-98", { phone: "+33063998" }],
    ["nour@example.org", { mail: "nour@example.org" }],
    ["a@b.org?bcc=x@y.org", {}],
    ["javascript:alert(1)", {}],
    ["ask Paul", {}],
    ["", {}],
  ])("reads %s", (contact, expected) => {
    expect(reach(contact)).toEqual(expected);
  });
});
