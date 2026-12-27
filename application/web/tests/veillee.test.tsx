// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import { ANSWER, notice, PROFILE, READING, RUNNING, serve, UNDERSTOOD } from "./data";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };
const LINK = `veillee_${"a".repeat(43)}`;
const SPACE = { profile: PROFILE, answer: ANSWER, reading: READING, choices: {} };

function open(hash = "") {
  window.location.hash = hash;
  return render(<App config={config} />);
}

async function check(container: Element) {
  // jsdom draws nothing: the contrasts are checked in a real browser.
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations.map(({ id, nodes }) => `${id}: ${nodes[0].html}`)).toEqual([]);
}

function tell(text: string) {
  fireEvent.change(screen.getByLabelText("Your firm, in your own words"), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sort the notices" }));
}

beforeEach(() => {
  window.location.hash = "";
});
afterEach(() => vi.unstubAllGlobals());

describe("the home page", () => {
  const routes = {
    ...RUNNING,
    "POST /api/veillee/understand": UNDERSTOOD,
    "POST /api/veillee/sort": { answer: ANSWER, reading: READING },
  };

  it("sorts what was described, and says why", async () => {
    const calls = serve(routes);
    const { container } = open();
    tell("I am a plumber in Angers");

    const card = await screen.findByRole("article", { name: "Lot 6 Plomberie" });
    expect(
      within(card).getByText("Lot 6 names your trade: Plumbing, heating, ventilation."),
    ).toBeVisible();
    expect(within(card).getByRole("link", { name: "Official notice 27-1" })).toHaveAttribute(
      "href",
      "https://www.boamp.fr/pages/avis/?q=idweb:27-1",
    );
    // The words of the buyer stay in French, and say so.
    expect(screen.getByText("Visite obligatoire le 2 janvier")).toHaveAttribute("lang", "fr");
    expect(screen.getByText(/− 1,864 too far/)).toBeVisible();
    const sent = calls.find(({ route }) => route === "POST /api/veillee/sort");
    expect(sent?.body).toEqual(PROFILE);
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "The sorting of today" })).toHaveFocus(),
    );
    await check(container);
  });

  it("asks for what it did not understand, and never guesses it", async () => {
    const calls = serve({
      ...routes,
      "POST /api/veillee/understand": { ...UNDERSTOOD, postcode: "", town: "", said: {} },
    });
    const { container } = open();
    tell("I am a plumber");

    await screen.findByRole("heading", { name: "One answer is missing" });
    fireEvent.click(screen.getByRole("button", { name: "Sort with these answers" }));
    expect(screen.getByRole("alert")).toHaveTextContent("postal code");
    expect(calls.map(({ route }) => route)).not.toContain("POST /api/veillee/sort");
    await check(container);

    fireEvent.change(screen.getByLabelText(/^Postal code/), { target: { value: "49100" } });
    fireEvent.click(screen.getByRole("button", { name: "Sort with these answers" }));
    await screen.findByRole("article", { name: "Lot 6 Plomberie" });
    expect(calls.at(-1)?.body).toMatchObject({ postcode: "49100", trades: ["plumbing"] });
  });

  it("sorts again without the reason that left a notice out", async () => {
    const calls = serve(routes);
    open();
    tell("I am a plumber in Angers");

    fireEvent.click(await screen.findByRole("button", { name: "Go up to 45 km" }));
    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ radius: 45 }));
    fireEvent.click(await screen.findByRole("button", { name: "Accept “swimming pool”" }));
    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ refused: [] }));
  });

  it("says that nothing was ever read, instead of that there is nothing", async () => {
    const empty = { ...ANSWER, evening: [], ask: [], near: [], others: [], reasons: {} };
    serve({
      ...routes,
      "POST /api/veillee/sort": { answer: empty, reading: { done_at: null, failing: false } },
    });
    open();
    tell("I am a plumber in Angers");

    expect(await screen.findByText(/has not read any notice yet/)).toBeVisible();
  });

  it("says that the notices are old", async () => {
    serve({
      ...routes,
      "POST /api/veillee/sort": {
        answer: ANSWER,
        reading: { done_at: "2026-01-01T00:00:00Z", failing: true },
      },
    });
    open();
    tell("I am a plumber in Angers");

    expect(await screen.findByText(/some are surely missing/)).toHaveTextContent(
      "The last reading failed.",
    );
  });

  it("says why it failed", async () => {
    serve({ ...routes, "POST /api/veillee/understand": 429 });
    open();
    tell("I am a plumber in Angers");

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests");
  });

  it("shows five notices, then the others", async () => {
    const evening = Array.from({ length: 8 }, (_, index) => notice(`27-${10 + index}`));
    serve({
      ...routes,
      "POST /api/veillee/sort": { answer: { ...ANSWER, evening, ask: [] }, reading: READING },
    });
    open();
    tell("I am a plumber in Angers");

    expect(await screen.findAllByRole("article")).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show 3 more notices" }));
    expect(screen.getAllByRole("article")).toHaveLength(8);
  });

  it("opens a private link only when it is asked", async () => {
    const calls = serve({
      ...routes,
      "POST /api/veillee/spaces": { key: LINK },
      "GET /api/veillee/space": SPACE,
    });
    open();
    tell("I am a plumber in Angers");
    const keep = await screen.findByRole("button", { name: "Make my private link" });
    expect(calls.map(({ route }) => route)).not.toContain("POST /api/veillee/spaces");

    fireEvent.click(keep);

    await screen.findByRole("heading", { name: "Your evenings" });
    expect(window.location.hash).toBe(`#${LINK}`);
  });
});

describe("the example", () => {
  it("is shown without links to notices that do not exist", async () => {
    serve({
      ...RUNNING,
      "GET /api/veillee/example": { text: "I am a plumber", profile: PROFILE, answer: ANSWER },
    });
    const { container } = open("#example");

    await screen.findByRole("article", { name: "Lot 6 Plomberie" });
    expect(screen.queryByRole("link", { name: /Official notice/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /File of the buyer/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "I go for it" })).toBeNull();
    await check(container);
  });
});

describe("a private link", () => {
  it("keeps the choices", async () => {
    const calls = serve({
      ...RUNNING,
      "GET /api/veillee/space": SPACE,
      "PUT /api/veillee/space/choices/27-1": 204,
    });
    const { container } = open(LINK);
    const card = await screen.findByRole("article", { name: "Lot 6 Plomberie" });

    fireEvent.click(within(card).getByRole("button", { name: "I go for it" }));
    expect(await within(card).findByText("You go for it")).toBeVisible();
    expect(calls.at(-1)).toEqual({
      route: "PUT /api/veillee/space/choices/27-1",
      body: { choice: "go" },
      authorization: `Bearer ${LINK}`,
    });
    await check(container);

    fireEvent.click(within(card).getByRole("button", { name: "Not for me" }));
    expect(await screen.findByRole("button", { name: /^Take back/ })).toBeVisible();
  });

  it("deletes everything, once it is confirmed", async () => {
    const calls = serve({
      ...RUNNING,
      "GET /api/veillee/space": SPACE,
      "DELETE /api/veillee/space": 204,
    });
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    open(LINK);
    const button = await screen.findByRole("button", { name: "Delete everything" });

    fireEvent.click(button);
    expect(calls.map(({ route }) => route)).not.toContain("DELETE /api/veillee/space");
    confirm.mockReturnValue(true);
    fireEvent.click(button);

    await screen.findByRole("heading", { name: "Which public contract is worth your evening?" });
    expect(window.location.hash).toBe("");
  });

  it("says when it opens nothing", async () => {
    serve({ ...RUNNING, "GET /api/veillee/space": 401 });
    open(LINK);

    expect(await screen.findByRole("alert")).toHaveTextContent("This link opens nothing");
  });
});
