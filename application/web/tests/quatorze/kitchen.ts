// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import axe from "axe-core";
import { vi } from "vitest";

import type { Ingredient, Menu, PublicSheet, Recipe, Sheet, Whole } from "../../src/quatorze/types";

export function ingredient(name: string, more: Partial<Ingredient> = {}): Ingredient {
  return {
    id: `i-${name}`,
    name,
    supplier: "",
    contains: [],
    traces: [],
    confirmed_at: "2026-12-01T10:00:00Z",
    suggestion: null,
    ...more,
  };
}

export function recipe(name: string, more: Partial<Recipe> = {}): Recipe {
  return {
    id: `r-${name}`,
    name,
    dish: true,
    parts: [],
    own_traces: [],
    contains: {},
    traces: {},
    state: "ready",
    unconfirmed: [],
    empty: [],
    review_causes: [],
    ...more,
  };
}

export function menu(recipes: Recipe[], more: Partial<Menu> = {}): Menu {
  return {
    id: "m-menu",
    code: "public-code",
    name: "Menu",
    event_date: null,
    dishes: recipes.map(({ id }) => ({ recipe: id, section: "Mains" })),
    digest: "digest-1",
    current: true,
    changes: [],
    sheets: [{ number: 1, published_at: "2026-12-01T10:00:00Z" }],
    ...more,
  };
}

export function whole(more: Partial<Whole> = {}): Whole {
  return {
    kitchen: { name: "Léa’s Kitchen", example: false, expires_on: "2028-01-28" },
    ingredients: [],
    recipes: [],
    menus: [menu([])],
    ...more,
  };
}

export const SHEET: Sheet = {
  number: 1,
  published_at: "2026-12-01T10:00:00Z",
  replaced_at: null,
  content: {
    kitchen: "Léa’s Kitchen",
    menu: "Menu",
    event_date: null,
    dishes: [
      {
        id: "r-quiche",
        section: "Mains",
        name: "Quiche",
        contains: { "gluten:wheat": ["Flour"], milk: ["Butter"] },
        traces: { soybeans: ["Flour"] },
      },
      {
        id: "r-fruit",
        section: "Desserts",
        name: "Fruit",
        contains: {},
        traces: {},
      },
    ],
  },
};

export const PUBLIC: PublicSheet = {
  number: 3,
  published_at: "2026-12-01T10:00:00Z",
  kitchen: "Léa’s Kitchen",
  menu: "Menu",
  event_date: null,
  example: false,
  dishes: [
    dish("Quiche", ["gluten:wheat", "milk"], ["soybeans"]),
    dish("Fruit", [], []),
    dish("Fondant", ["eggs"], ["nuts"]),
    dish("Soup", ["celery"], [], true),
  ],
};

export function dish(name: string, contains: string[], traces: string[], checking = false) {
  return { section: "Mains", name, contains, traces, checking };
}

export interface Call {
  method: string;
  path: string;
  body: unknown;
  authorization: string | undefined;
}

type Answers = Record<string, unknown>;

/** Answers `METHOD /path` with a body, or with an error `{ status, detail }`. Gives the calls
 * that were made. */
export function serve(answers: Answers): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit = {}) => {
      const path = new URL(url, "http://page.test").pathname.replace("/api/quatorze", "");
      const method = init.method ?? "GET";
      calls.push({
        method,
        path,
        body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
        authorization: (init.headers as Record<string, string> | undefined)?.["Authorization"],
      });
      const answer = answers[`${method} ${path}`];
      if (answer === undefined) return Promise.reject(new TypeError("no network"));
      const { status = 200, detail } = answer as { status?: number; detail?: unknown };
      return Promise.resolve(
        new Response(JSON.stringify(status === 200 ? answer : { detail }), { status }),
      );
    }),
  );
  return calls;
}

/** What axe finds on the page. jsdom draws nothing: the contrast is not checked here. */
export async function violations(): Promise<string[]> {
  const options = { rules: { "color-contrast": { enabled: false } } };
  const { violations } = await axe.run(document.body, options);
  return violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html}`);
}
