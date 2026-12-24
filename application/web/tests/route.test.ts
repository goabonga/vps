// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { eventHash, readRoute } from "../src/route";

describe("readRoute", () => {
  it("opens the event of a link", () => {
    expect(readRoute(eventHash("piedleve_coordinator_a-b_C"))).toEqual({
      page: "event",
      secret: "piedleve_coordinator_a-b_C",
    });
  });

  it.each([
    "",
    "#",
    "#/coordinator/",
    "#/coordinator/x",
    "#/other/piedleve_coordinator_x",
    "#/coordinator/piedleve_x/y",
  ])("goes home for %s", (hash) => {
    expect(readRoute(hash)).toEqual({ page: "home" });
  });
});
