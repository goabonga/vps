// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { free, planOf, seatsOf } from "../src/plan";
import { event } from "./event";

const plan = planOf(event());

describe("seatsOf", () => {
  it("does not count the absent", () => {
    const shift = plan.shifts.get("bar")!;

    expect(free(shift, seatsOf(plan).get("bar")!)).toBe(1);
  });
});
