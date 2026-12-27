// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../../src/App";
import type { Whole } from "../../src/quatorze/types";
import { SHEET, ingredient, menu, recipe, serve, violations, whole } from "./kitchen";

const SECRET = "the-secret";
const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

function open(path: string) {
  window.location.hash = path;
  return render(<App config={config} />);
}

const button = (name: string) => screen.getByRole("button", { name });

beforeEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const BUTTER = ingredient("Butter", {
  contains: ["milk"],
  confirmed_at: null,
  suggestion: { contains: ["milk"], read_label: false },
});
const TOAST = recipe("Toast", {
  parts: [{ ingredient: "i-Butter", recipe: null }],
  contains: { milk: ["Butter"] },
  state: "to_check",
  unconfirmed: ["Butter"],
});
const WAITING = whole({
  ingredients: [BUTTER],
  recipes: [TOAST],
  menus: [menu([TOAST], { sheets: [], current: false })],
});

describe("the first page", () => {
  it("creates a kitchen, and shows its secret link first", async () => {
    const calls = serve({
      "POST /kitchens": { secret: SECRET },
      "GET /kitchen": whole(),
    });
    open("");
    expect(await violations()).toEqual([]);

    fireEvent.change(screen.getByLabelText("Name of your kitchen"), {
      target: { value: "Léa’s Kitchen" },
    });
    fireEvent.click(button("Start"));

    expect(await screen.findByText(/#\/k\/the-secret\/menu/)).toBeVisible();
    expect(calls[0]).toMatchObject({
      method: "POST",
      body: { name: "Léa’s Kitchen", menu: "Menu" },
    });
    // The secret is in a header, never in an address.
    expect(calls[1]).toMatchObject({ path: "/kitchen", authorization: `Bearer ${SECRET}` });
    expect(await violations()).toEqual([]);
  });

  it("says when nothing was created", async () => {
    serve({ "POST /examples": { status: 429, detail: { code: "too_many", seconds: 9 } } });
    open("");

    fireEvent.click(button("Look at an example"));

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests");
  });
});

describe("a menu", () => {
  it("cannot be published while an ingredient is to confirm", async () => {
    serve({ "GET /kitchen": WAITING });
    open(`#/k/${SECRET}`);

    expect(await screen.findByRole("link", { name: "1 ingredient to confirm" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Publish/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /Print/ })).toBeNull();
    expect(await violations()).toEqual([]);
  });

  it("says what a new version changes, and publishes what was shown", async () => {
    const changes = [
      {
        name: "Toast",
        kind: "changed" as const,
        added: ["soybeans", "traces/fish"],
        removed: [],
      },
    ];
    const ready = recipe("Toast", { contains: { milk: ["Butter"] } });
    const calls = serve({
      "GET /kitchen": whole({
        recipes: [ready],
        menus: [menu([ready], { current: false, changes, digest: "seen" })],
      }),
      "POST /menus/m-menu/publish": whole({ recipes: [ready], menus: [menu([ready])] }),
    });
    open(`#/k/${SECRET}`);

    const row = (await screen.findAllByText("Toast"))[0]?.closest("li");
    expect(row).toHaveTextContent("+ soybeans, Possible traces: fish");
    fireEvent.click(button("Publish version 2"));

    expect(await screen.findByRole("link", { name: "Print the sheet" })).toBeVisible();
    expect(calls.at(-1)?.body).toEqual({ digest: "seen" });
  });

  it("keeps the kitchen on the screen when a change fails", async () => {
    serve({ "GET /kitchen": whole({ recipes: [recipe("Toast")] }) });
    open(`#/k/${SECRET}/recipe/r-Toast`);

    fireEvent.click(await screen.findByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was saved");
    expect(screen.getByLabelText("Name of the dish")).toHaveValue("Toast");
  });
});

describe("the confirmation of an ingredient", () => {
  it("says in the button what is confirmed", async () => {
    const confirmed = whole({ ...WAITING, ingredients: [ingredient("Butter")] });
    const calls = serve({
      "GET /kitchen": WAITING,
      "PUT /ingredients/i-Butter": confirmed,
    });
    open(`#/k/${SECRET}/confirm`);

    const question = await screen.findByRole("group", { name: "What does it contain?" });
    expect(await violations()).toEqual([]);
    expect(within(question).getByRole("button", { name: "Milk" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(within(question).getByRole("button", { name: "Cereals containing gluten" }));
    fireEvent.click(within(question).getByRole("button", { name: "wheat" }));
    fireEvent.click(button("I confirm: cereals containing gluten (wheat), milk"));

    expect(await screen.findByText("Every ingredient is confirmed.")).toBeVisible();
    expect(calls.at(-1)?.body).toMatchObject({
      contains: ["milk", "gluten:wheat"],
      confirmed: true,
      acknowledged: false,
    });
  });

  it("keeps a trace as a trace", async () => {
    const flour = ingredient("Flour", { contains: ["gluten:wheat"], traces: ["soybeans"] });
    const waiting = { ...flour, confirmed_at: null };
    const quiche = recipe("Quiche", { parts: [{ ingredient: "i-Flour", recipe: null }] });
    const calls = serve({
      "GET /kitchen": whole({ ingredients: [flour], recipes: [quiche] }),
      "PUT /ingredients/i-Flour": whole({ ingredients: [waiting], recipes: [quiche] }),
    });
    open(`#/k/${SECRET}/ingredient/i-Flour`);
    const sent = { contains: ["gluten:wheat"], traces: ["soybeans"] };

    fireEvent.click(await screen.findByRole("button", { name: "The product changed" }));
    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ ...sent, confirmed: false }));
    await waitFor(() =>
      expect(button("I confirm: cereals containing gluten (wheat)")).toBeEnabled(),
    );
    fireEvent.click(button("I confirm: cereals containing gluten (wheat)"));

    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ ...sent, confirmed: true }));
  });

  it("asks again before a suggestion is left out", async () => {
    const calls = serve({
      "GET /kitchen": WAITING,
      "PUT /ingredients/i-Butter": {
        status: 409,
        detail: { code: "suggestion_dropped", missing: ["milk"] },
      },
    });
    open(`#/k/${SECRET}/confirm`);

    const question = await screen.findByRole("group", { name: "What does it contain?" });
    fireEvent.click(within(question).getByRole("button", { name: "Milk" }));
    fireEvent.click(button("I confirm: none of the 14 allergens"));

    expect(await screen.findByRole("alert")).toHaveTextContent("usually contains: milk");
    fireEvent.click(button("Yes, there is no: milk"));
    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ acknowledged: true }));
  });
});

describe("a recipe", () => {
  const sauce = recipe("Sauce", { dish: false });

  it("takes several ingredients at once, with what is still in the box", async () => {
    const calls = serve({
      "GET /catalogue": [{ name: "flour", contains: ["gluten:wheat"], read_label: true }],
      "GET /kitchen": whole({ ingredients: [ingredient("Butter")], recipes: [sauce] }),
      "POST /recipes": WAITING,
    });
    open(`#/k/${SECRET}/recipe/new-m-menu`);

    fireEvent.change(await screen.findByLabelText("Name of the dish"), {
      target: { value: "Pie" },
    });
    fireEvent.change(screen.getByLabelText("Section"), { target: { value: "Desserts" } });
    const box = screen.getByLabelText("Ingredient or base");
    fireEvent.change(box, { target: { value: "butter, sauce, flo" } });
    fireEvent.click(await screen.findByRole("button", { name: "flour" }));
    expect(box).toHaveValue("");
    expect(await violations()).toEqual([]);
    fireEvent.change(box, { target: { value: "salt" } });
    fireEvent.click(button("Save"));

    await waitFor(() => expect(window.location.hash).toBe(`#/k/${SECRET}/menu/m-menu`));
    expect(calls.find(({ method }) => method === "POST")?.body).toEqual({
      name: "Pie",
      dish: true,
      traces: [],
      parts: [
        { ingredient: "i-Butter" },
        { recipe: "r-Sauce" },
        { name: "flour" },
        { name: "salt" },
      ],
      menu: "m-menu",
      section: "Desserts",
    });
  });

  it("is approved with what the person saw", async () => {
    const changed = recipe("Pie", {
      contains: { milk: ["Butter"] },
      traces: { nuts: ["Flour"] },
      state: "to_review",
      review_causes: ["Butter"],
    });
    const calls = serve({
      "GET /kitchen": whole({ recipes: [changed] }),
      "POST /recipes/r-Pie/approve": whole({ recipes: [recipe("Pie")] }),
    });
    open(`#/k/${SECRET}/review`);

    expect(await screen.findByText("Changed: Butter")).toBeVisible();
    expect(await violations()).toEqual([]);
    fireEvent.click(button("Checked"));

    expect(await screen.findByText("Nothing to review.")).toBeVisible();
    expect(calls.at(-1)?.body).toEqual({ contains: ["milk"], traces: ["nuts"] });
  });
});

describe("the printed sheet", () => {
  const state: Whole = whole({ recipes: [recipe("Quiche")] });

  it("does not need the secret in its address", async () => {
    serve({ "GET /kitchen": state, "GET /menus/m-menu/sheets/1": SHEET });
    open(`#/k/${SECRET}`);
    await screen.findByText("Your menu is empty");

    act(() => {
      window.location.hash = "#/p/m-menu/1";
    });

    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("columnheader")).toHaveLength(15);
    const row = within(table).getByRole("row", { name: /^Quiche/ });
    const cells = within(row).getAllByRole("cell");
    expect(cells[0]).toHaveTextContent("wheat");
    expect(within(cells[5] as HTMLElement).getByRole("img")).toHaveAccessibleName(
      "possible traces",
    );
    expect(await violations()).toEqual([]);

    // Soy is a trace: a mark that says so, and no word that it is in the dish.
    expect(
      within(cells[5] as HTMLElement).queryByRole("img", { name: /in the ingredients|contains/i }),
    ).toBeNull();

    fireEvent.click(button("Labels"));
    expect(screen.getByText("Possible traces: soybeans")).toBeVisible();
    expect(
      screen.getByText("None of the 14 allergens among the declared ingredients"),
    ).toBeVisible();
  });

  it("says that it was replaced", async () => {
    window.sessionStorage.setItem("quatorze.current", JSON.stringify(SECRET));
    const old = { ...SHEET, replaced_at: "2026-12-05T10:00:00Z" };
    serve({ "GET /kitchen": state, "GET /menus/m-menu/sheets/1": old });
    open("#/p/m-menu/1");

    expect(await screen.findByText("Version replaced on 5 December 2026")).toBeVisible();
  });

  it("sends whoever has no kitchen open back home", () => {
    serve({});
    open("#/p/m-menu/1");

    expect(screen.getByRole("alert")).toHaveTextContent("secret link");
  });
});

it("forgets a kitchen that no longer exists", async () => {
  window.localStorage.setItem(
    "quatorze.kitchens",
    JSON.stringify([{ secret: SECRET, name: "Léa’s Kitchen" }]),
  );
  serve({ "GET /kitchen": { status: 404, detail: { code: "unknown_kitchen" } } });
  open(`#/k/${SECRET}`);

  expect(await screen.findByRole("alert")).toHaveTextContent("does not exist");
  expect(window.localStorage.getItem("quatorze.kitchens")).toBe("[]");
});

it("deletes everything only after a second answer", async () => {
  const calls = serve({ "GET /kitchen": whole(), "DELETE /kitchen": {} });
  open(`#/k/${SECRET}/settings`);

  fireEvent.click(await screen.findByRole("button", { name: "Delete everything" }));
  expect(calls.every(({ method }) => method === "GET")).toBe(true);
  expect(await violations()).toEqual([]);
  fireEvent.click(button("Yes, delete everything"));

  await waitFor(() => expect(window.location.hash).toBe("#/"));
  expect(calls.at(-1)?.method).toBe("DELETE");
});
