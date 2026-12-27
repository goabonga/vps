// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { describe, expect, it } from "vitest";

import { linkTo, readRoute } from "../src/route";

describe("readRoute", () => {
  it.each([
    [linkTo("35238"), { town: "35238", network: "" }],
    [linkTo("2A004", "02A000123"), { town: "2A004", network: "02A000123" }],
    [linkTo("example", "EXAMPLE01"), { town: "example", network: "EXAMPLE01" }],
  ])("reads %s", (hash, route) => {
    expect(readRoute(hash)).toEqual(route);
  });

  it.each(["", "#", "#/", "#/../api", "#/35238/../../x", "#/35238/035000001/x", "#/<b>"])(
    "opens the search for %s",
    (hash) => {
      expect(readRoute(hash)).toEqual({ town: "", network: "" });
    },
  );
});
