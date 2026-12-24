// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { hashOf, readView, type View } from "../src/route";
import { SECRET } from "./site";

describe("the addresses", () => {
  it("are read as they are written", () => {
    const views: View[] = [
      { name: "home" },
      { name: "site", secret: SECRET },
      { name: "fault", secret: SECRET, number: 12 },
      ...(["send", "finding", "summary", "links"] as const).map((name) => ({
        name,
        secret: SECRET,
      })),
    ];
    for (const view of views) {
      expect(readView(hashOf(view))).toEqual(view);
    }
  });

  it("lead to the site, or to the first page, when they are broken", () => {
    expect(readView(`#${SECRET}/fault/x`)).toEqual({ name: "site", secret: SECRET });
    expect(readView(`#${SECRET}/constructor`)).toEqual({ name: "site", secret: SECRET });
    expect(readView("#content")).toEqual({ name: "home" });
    expect(readView("#../../x")).toEqual({ name: "home" });
  });
});
