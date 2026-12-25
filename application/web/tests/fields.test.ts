// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import type { Field } from "../src/client";
import { heldBy, join, nameOf, toggle, treeOf } from "../src/fields";

const field = (address: string): Field => ({ address, type: "", required: false });

describe("treeOf", () => {
  it("shows the items of a list on the line of the list", () => {
    const [root] = treeOf(["200", "200/data", "200/data/*", "200/data/*/id"].map(field));

    expect(root?.children).toHaveLength(1);
    expect(root?.children[0]?.name).toBe("data[]");
    expect(root?.children[0]?.children[0]).toMatchObject({ name: "id", address: "200/data/*/id" });
  });

  it("gives a place to the parameters", () => {
    const [root] = treeOf(["query/a", "query/b"].map(field));

    expect(root).toMatchObject({ name: "query" });
    expect(root?.children.map((one) => one.name)).toEqual(["a", "b"]);
  });
});

describe("the names", () => {
  it.each(["a/b", "~", "*", "~1", "plain"])("come back from an address: %s", (name) => {
    const address = join("body", name);

    expect(address.split("/")).toHaveLength(2);
    expect(address).not.toBe("body/*");
    expect(nameOf(address.slice(5))).toBe(name);
  });
});

describe("toggle", () => {
  it("replaces the fields of an object by the whole object", () => {
    const used = new Set(["200/a/x", "200/ab", "200/a/y"]);

    expect([...toggle(used, "200/a")]).toEqual(["200/ab", "200/a"]);
    expect([...toggle(new Set(["200/a"]), "200/a")]).toEqual([]);
  });

  it("knows what a whole object holds", () => {
    expect(heldBy(new Set(["200/a"]), "200/a/x/y")).toBe(true);
    expect(heldBy(new Set(["200/a"]), "200/ab")).toBe(false);
  });
});
