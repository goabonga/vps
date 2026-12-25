// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { compare, money, newer, perPeriod, saving, size } from "../src/format";
import { catalogue } from "./shop";

const [k3s] = catalogue.solutions;
const spaces = (text: string) => text.replace(/\s/g, " ");

describe("the prices", () => {
  it("only show the cents that there are", () => {
    expect(spaces(money(1900, "eur"))).toBe("€19");
    expect(spaces(money(1583, "eur"))).toBe("€15.83");
    expect(spaces(perPeriod(catalogue.offer, "year"))).toBe("€190 per year");
  });

  it("say what the year saves", () => {
    expect(saving(catalogue.offer)).toBe(3800);
  });
});

describe("the versions", () => {
  it("are compared as numbers, not as texts", () => {
    expect(compare("1.10.0", "1.9.0")).toBeGreaterThan(0);
    expect(compare("1.9.0", "1.9.0")).toBe(0);
    expect(compare("1.9.9", "2.0.0")).toBeLessThan(0);
  });

  it("are new after the last one that was downloaded, in any order", () => {
    const downloads = ["1.9.0", "1.0.0"].map((number) => ({ slug: "k3s-server", number }));
    const { have, versions } = newer(k3s, downloads);

    expect(have).toBe("1.9.0");
    expect(versions.map((version) => version.number)).toEqual(["1.10.0"]);
  });

  it("are all new without a download, whatever was taken elsewhere", () => {
    const { have, versions } = newer(k3s, [{ slug: "ubuntu-server", number: "9.0.0" }]);

    expect(have).toBeUndefined();
    expect(versions).toHaveLength(3);
  });
});

it("gives a size that can be read", () => {
  expect(spaces(size(32_000))).toBe("32 kB");
  expect(spaces(size(2_460_000))).toBe("2.5 MB");
  expect(spaces(size(12))).toBe("1 kB");
});
