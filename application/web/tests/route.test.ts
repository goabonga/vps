// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { byComponent } from "../src/group";
import { prefixesOf } from "../src/prefixes";
import { keyIn, link, parse } from "../src/route";
import { finding, KEY, VERSION } from "./api";

describe("The addresses", () => {
  it.each(["send", "product", "version", "report"] as const)(
    "reads back its link: %s",
    (screen) => {
      expect(parse(link(KEY, screen, VERSION))).toMatchObject({ screen, key: KEY });
    },
  );

  it("goes home when there is no key, and to the space when the rest is unknown", () => {
    expect(parse("#/e/secret/version/1")).toEqual({ screen: "home" });
    expect(parse(`#/e/${KEY}/version/../x`)).toEqual({ screen: "space", key: KEY });
  });

  it("finds the key of a link that was pasted", () => {
    expect(keyIn(` https://page.test/#/e/${KEY}/send `)).toBe(KEY);
    expect(keyIn("https://page.test/")).toBe("");
  });
});

describe("The lists", () => {
  it("groups the vulnerabilities by component, in their order", () => {
    const other = finding({
      key: "CVE-2",
      components: [{ ecosystem: "npm", package: "right", version: "2.0", fixed: [] }],
    });
    const groups = byComponent([finding(), other, finding({ key: "CVE-3" })]);

    expect(groups.map((group) => [group.name, group.findings.length])).toEqual([
      ["left 1.0.0", 2],
      ["right 2.0", 1],
    ]);
  });

  it("reads the starts of names", () => {
    expect(prefixesOf(" @acme/, com.acme ,,")).toEqual(["@acme/", "com.acme"]);
  });
});
