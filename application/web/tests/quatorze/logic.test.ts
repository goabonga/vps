// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe as suite, expect, it } from "vitest";

import { FAMILIES, describe, kindsOf, nameOf } from "../../src/quatorze/allergens";
import { ApiError } from "../../src/quatorze/client";
import { groupOf } from "../../src/quatorze/filter";
import { messageOf } from "../../src/quatorze/messages";
import { addParts, choices, ofName, readParts, toChange } from "../../src/quatorze/parts";
import { kitchenPath, printPath, publicPath, readRoute } from "../../src/quatorze/route";
import { bySection } from "../../src/quatorze/sections";
import { formatDate, t } from "../../src/quatorze/texts";
import { dish, ingredient, recipe, whole } from "./kitchen";

suite("the names of the allergens", () => {
  it("has the fourteen, as the regulation names them", () => {
    expect(FAMILIES.map(({ code }) => nameOf(code))).toEqual([
      "Cereals containing gluten",
      "Crustaceans",
      "Eggs",
      "Fish",
      "Peanuts",
      "Soybeans",
      "Milk",
      "Nuts",
      "Celery",
      "Mustard",
      "Sesame seeds",
      "Sulphur dioxide and sulphites",
      "Lupin",
      "Molluscs",
    ]);
  });

  it("writes them in full, in the order of the regulation, with their kinds", () => {
    expect(describe(["milk", "nuts:almond", "nuts:walnut", "gluten:wheat"])).toBe(
      "cereals containing gluten (wheat), milk, nuts (almonds, walnuts)",
    );
    expect(describe(["nuts:almond", "nuts"])).toBe("nuts (almonds, not specified)");
    expect(kindsOf(["gluten"], "gluten")).toEqual(["cereal not specified"]);
  });

  it("shows a code that it does not know rather than nothing", () => {
    expect(describe(["milk", "kiwi"])).toContain("kiwi");
  });
});

suite("the choice of a client", () => {
  const milk = new Set(["milk"]);

  it("finds an allergen by any of its kinds", () => {
    expect(groupOf(dish("a", ["nuts:almond"], []), new Set(["nuts"]))).toBe("contains");
    expect(groupOf(dish("a", ["eggs"], ["milk"]), milk)).toBe("traces");
    expect(groupOf(dish("a", ["eggs"], []), milk)).toBe("none");
  });

  it("never says that a dish does not declare it while it is being checked", () => {
    expect(groupOf(dish("a", [], [], true), milk)).toBe("checking");
    expect(groupOf(dish("a", [], ["milk"], true), milk)).toBe("checking");
    expect(groupOf(dish("a", ["milk"], [], true), milk)).toBe("contains");
  });
});

suite("the quick entry", () => {
  const known = choices(
    whole({
      ingredients: [ingredient("Crème fraîche"), ingredient("Butter")],
      recipes: [recipe("Purée", { dish: false }), recipe("Gratin")],
    }),
    "r-Gratin",
  );

  it("reads a list, and finds what the kitchen has", () => {
    const parts = readParts("butter, creme fraiche;flour\n , PUREE, !", known);

    expect(parts.map(toChange)).toEqual([
      { ingredient: "i-Butter" },
      { ingredient: "i-Crème fraîche" },
      { name: "flour" },
      { recipe: "r-Purée" },
    ]);
  });

  it("does not offer a recipe to itself", () => {
    expect(known.map(({ label }) => label)).toEqual(["Purée", "Crème fraîche", "Butter"]);
  });

  it("keeps each part once", () => {
    expect(addParts([ofName("salt")], [ofName("Salt"), ofName("pepper")])).toHaveLength(2);
  });
});

suite("the addresses", () => {
  it("are read as they are written", () => {
    expect(readRoute(kitchenPath("s", "recipe", "r"))).toEqual({
      page: "kitchen",
      secret: "s",
      view: "recipe",
      id: "r",
    });
    expect(readRoute(kitchenPath("s"))).toMatchObject({ view: "menu", id: "" });
    expect(readRoute(printPath("m", 2))).toEqual({ page: "print", menu: "m", number: 2 });
    expect(readRoute(publicPath("c"))).toEqual({ page: "public", code: "c" });
  });

  it("lead home when they say nothing", () => {
    for (const hash of ["", "#", "#/", "#/k", "#/p/m/x", "#/zorglub/1"]) {
      expect(readRoute(hash)).toEqual({ page: "home" });
    }
  });
});

suite("the messages", () => {
  it("name what blocks", () => {
    const cycle = new ApiError("cycle", { recipes: ["Sauce", "Stock", "Sauce"] });
    expect(messageOf(cycle)).toContain("Sauce → Stock → Sauce");
    expect(messageOf(new ApiError("name_taken", { name: "Butter" }))).toContain("Butter");
  });

  it("say something about an error that nobody foresaw", () => {
    expect(messageOf(new ApiError("zorglub"))).toBe(t.failed);
    expect(messageOf(new TypeError("x"))).toBe(t.failed);
  });

  it("write a day without moving it to another time zone", () => {
    expect(formatDate("2027-05-15")).toBe("15 May 2027");
  });
});

it("keeps the dishes of a section together", () => {
  const dishes = ["a", "b", "a"].map((section, id) => ({ section, id }));
  expect(bySection(dishes).map(([name, all]) => [name, all.map(({ id }) => id)])).toEqual([
    ["a", [0, 2]],
    ["b", [1]],
  ]);
});
