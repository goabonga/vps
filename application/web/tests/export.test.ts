// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { sort } from "../src/export";
import { site } from "./site";

describe("the state of the work", () => {
  it("does not say that a fault is corrected while a question is open", () => {
    expect(sort(site).fixed.map((one) => one.number)).toEqual([4]);
    expect(sort(site).questions.map((one) => one.number)).toEqual([6]);
  });
});
