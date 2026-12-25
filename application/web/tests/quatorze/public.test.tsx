// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../../src/App";
import { PUBLIC, serve, violations } from "./kitchen";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

function open() {
  window.location.hash = "#/m/code";
  return render(<App config={config} />);
}

const names = (section: HTMLElement) =>
  within(section)
    .getAllByRole("heading", { level: 3 })
    .map((heading) => heading.textContent);

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

it("shows every dish in words, and which one is being checked", async () => {
  const calls = serve({ "GET /public/code": PUBLIC });
  open();

  const quiche = (await screen.findByRole("heading", { name: "Quiche" })).closest("li");
  expect(quiche).toHaveTextContent("Contains cereals containing gluten (wheat), milk");
  expect(quiche).toHaveTextContent("Possible traces: soybeans");
  const soup = screen.getByRole("heading", { name: "Soup" }).closest("li");
  expect(soup).toHaveTextContent("Ask the staff");
  expect(calls[0]?.authorization).toBeUndefined();
  expect(await violations()).toEqual([]);
});

it("sorts the dishes for an allergen without promising anything", async () => {
  serve({ "GET /public/code": PUBLIC });
  open();

  fireEvent.click(await screen.findByLabelText("Nuts"));
  fireEvent.click(screen.getByLabelText("Milk"));

  const group = (name: RegExp) => screen.getByRole("heading", { level: 2, name }).parentElement!;
  expect(names(group(/^Contain/))).toEqual(["Quiche"]);
  expect(names(group(/^Possible traces/))).toEqual(["Fondant"]);
  // Nothing says that it holds milk, but nobody checked it since it changed.
  expect(names(group(/being checked/))).toEqual(["Soup"]);
  expect(names(group(/not declared/))).toEqual(["Fruit"]);
  expect(group(/not declared/)).toHaveTextContent("This is not a guarantee");
  expect(screen.getByRole("status")).toHaveTextContent("1 dish contains a chosen allergen");
  expect(document.body.textContent).not.toMatch(/\bsafe\b|harmless|without risk/i);
  expect(await violations()).toEqual([]);

  fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
  expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(4);
});

it("sends to the staff when the page is gone", async () => {
  serve({ "GET /public/code": { status: 404, detail: { code: "unknown_sheet" } } });
  open();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Ask the staff for the list of allergens",
  );
});

it("sends to the staff when nothing answers, and tries again", async () => {
  serve({});
  open();
  expect(await screen.findByRole("alert")).toHaveTextContent("Ask the staff for the printed sheet");

  serve({ "GET /public/code": PUBLIC });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("heading", { name: "Quiche" })).toBeVisible();
});

it("does not keep an old answer on the screen", async () => {
  serve({ "GET /public/code": PUBLIC });
  open();
  await screen.findByRole("heading", { name: "Quiche" });

  serve({});
  document.dispatchEvent(new Event("visibilitychange"));

  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Quiche" })).toBeNull();
});
