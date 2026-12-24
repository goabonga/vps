// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { readRoute, writeRoute } from "../src/route";

describe("the route", () => {
  const link = `accroc_link_${"a".repeat(43)}`;
  const api = "0b7c3f2e-0000-4000-8000-000000000000";

  it("comes back from the address", () => {
    expect(readRoute(writeRoute({ link, api, view: "uses" }))).toEqual({
      link,
      api,
      view: "uses",
    });
  });

  it.each(["", "#", "#link=x", "#link=accroc_link_../x&api=1"])("ignores %j", (hash) => {
    expect(readRoute(hash)).toEqual({ link: "", api: "", view: "" });
  });
});
