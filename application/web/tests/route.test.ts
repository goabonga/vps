// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { crateLink, keyIn, link, loanLink, parse } from "../src/route";
import { KEY, LOAN, TAG } from "./api";

describe("route", () => {
  it.each(["today", "lend", "stock", "labels"] as const)("opens %s from its link", (screen) => {
    expect(parse(link(KEY, screen))).toEqual({ screen, key: KEY });
  });

  it("opens a loan and a crate", () => {
    expect(parse(loanLink(KEY, LOAN))).toEqual({ screen: "loan", key: KEY, loan: LOAN });
    expect(parse(crateLink(TAG))).toEqual({ screen: "crate", tag: TAG });
  });

  it.each(["", "#/", "#/r/short", `#/r/${TAG}`, `#/c/${KEY}`, `#/r/${KEY}x!`])(
    "goes home from %s",
    (hash) => {
      expect(parse(hash)).toEqual({ screen: "home" });
    },
  );

  it("goes to the day from the bare link of a shed", () => {
    expect(parse(`#/r/${KEY}`)).toEqual({ screen: "today", key: KEY });
    expect(parse(`#/r/${KEY}/loan/../x`)).toEqual({ screen: "today", key: KEY });
  });

  it("finds the key in what somebody pastes", () => {
    expect(keyIn(` https://a.test/#/r/${KEY}/lend `)).toBe(KEY);
    expect(keyIn("hello")).toBe("");
  });
});
