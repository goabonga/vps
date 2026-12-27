// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { keyIn, link, parse } from "../src/route";
import { KEY } from "./example";

describe("the address", () => {
  it("opens a plan on the view that it names", () => {
    expect(parse(link(KEY, "season"))).toEqual({ screen: "plan", key: KEY, tab: "season" });
  });

  it("opens the promise when the view is missing or unknown", () => {
    expect(parse(link(KEY))).toMatchObject({ tab: "promise" });
    expect(parse(`${link(KEY)}/other`)).toMatchObject({ tab: "promise" });
  });

  it.each(["", "#", "#/", "#/p", "#/p/", "#/p/abc", `#/p/${KEY}%22`, "#/x"])(
    "opens the home page for %j",
    (hash) => expect(parse(hash)).toEqual({ screen: "home" }),
  );

  it("finds the key in a pasted link, whole or not", () => {
    expect(keyIn(` http://page.test/${link(KEY, "beds")} `)).toBe(KEY);
    expect(keyIn("http://page.test/")).toBe("");
  });
});
