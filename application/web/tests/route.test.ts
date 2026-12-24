// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { eventHash, ownLink, readRoute } from "../src/route";

describe("readRoute", () => {
  it("opens the page of each link", () => {
    expect(readRoute(eventHash("piedleve_coordinator_a-b_C"))).toEqual({
      page: "event",
      secret: "piedleve_coordinator_a-b_C",
    });
    expect(readRoute(new URL(ownLink("piedleve_volunteer_x")).hash)).toEqual({
      page: "mine",
      secret: "piedleve_volunteer_x",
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
