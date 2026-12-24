// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import type { SheetAnswer, TownAnswer } from "../src/client";
import { answered, episode, reading, substance, town } from "./answers";

const config = { apiUrl: "", ssrVersion: "" };
const TOWN = "/api/carafe/towns/35238";
const SHEET = `${TOWN}/networks/035000001`;

/** Answers each path with its bodies, one after the other, then with the last one. */
function serve(bodies: Record<string, unknown[]>) {
  const fetchMock = vi.fn((url: string) => {
    const left = bodies[url];
    const body = left && left.length > 1 ? left.shift() : left?.[0];
    return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function open(answer: SheetAnswer, where: TownAnswer = town) {
  serve({ [TOWN]: [where], [SHEET]: [answer] });
  render(<App config={config} />);
}

beforeEach(() => {
  window.history.replaceState(null, "", "/#/35238");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.history.replaceState(null, "", "/");
});

describe("a sheet", () => {
  it("opens at once when the town has one network", async () => {
    open(answered());

    await screen.findByRole("article");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Rennes (35)");
    expect(screen.getByText("No limit exceeded in the published results")).toBeVisible();
    expect(screen.getAllByText("Eau confor me aux exigences.")).not.toHaveLength(0);
  });

  it("says what nobody looked for, and the last time that somebody did", async () => {
    open(answered());

    const lead = (await screen.findByRole("rowheader", { name: /Lead/ })).closest("tr")!;
    expect(lead).toHaveTextContent(
      "Not looked for in the period. No result found since 1 October 2021.",
    );
    const pfas = screen.getByRole("rowheader", { name: /PFAS/ }).closest("tr")!;
    expect(pfas).toHaveTextContent("Before: less than 0.1 µg/L, on 4 May 2023.");
  });

  it("asks which network when the town has several", async () => {
    const networks = [
      { code: "035000001", name: "BOURG", districts: ["Centre"] },
      { code: "035000002", name: "HAUT", districts: ["Nord"] },
    ];
    open(answered(), { ...town, networks });

    const nav = await screen.findByRole("navigation", { name: "Networks of the town" });
    expect(within(nav).getByRole("link", { name: /Nord/ })).toHaveAttribute(
      "href",
      "#/35238/035000002",
    );
    expect(screen.queryByRole("article")).toBeNull();
    act(() => {
      window.location.hash = "#/35238/035000001";
    });
    expect(await screen.findByText(/only about: Centre/)).toBeVisible();
  });

  it("tells since when a limit is exceeded, with its results in a table", async () => {
    const dot = { point: "U1", kind: "value", reference: "none" } as const;
    const over = substance({
      readings: [reading({ point: "U1", text: "61", limit: "above" })],
      episodes: [episode({ point: "U1" })],
      series: [
        { ...dot, day: "2026-08-01", text: "49", number: 49, limit: "within" },
        { ...dot, day: "2026-09-01", text: "61", number: 61, limit: "above" },
        { ...dot, point: "", day: "2026-09-02", text: "5", number: 5, limit: "within" },
      ],
    });
    open(answered({ substances: [over], outside_limits: 2 }));

    expect(await screen.findByText(/1 substance above a quality limit/)).toBeVisible();
    // The results of the network are not the ones of the plant.
    expect(screen.getByRole("img", { name: /2 results from 1 August 2026/ })).toBeVisible();
    fireEvent.click(screen.getByText("The 2 results in a table"));
    expect(screen.getByRole("row", { name: "1 Sept 2026 61 mg/L outside" })).toBeVisible();
  });

  it("shows a conclusion on the usage of the water, even when it is not the last", async () => {
    const usage = {
      ...answered().sheet!.conclusions[0]!,
      id: "S0",
      day: "2026-09-01",
      text: "Déconseillée.",
      mentions: ["infants"],
    };
    open(answered({ usage }));

    const quote = (await screen.findByText("Déconseillée.")).closest("figure")!;
    expect(quote).toHaveTextContent("To read in full");
    // The official text stays in its language, apart from our words.
    expect(screen.getByText("Déconseillée.")).toHaveAttribute("lang", "fr");
    expect(quote).toHaveTextContent("In English, not the official text.");
    expect(quote).toHaveTextContent("limits on bacteria: met");
    expect(quote).toHaveTextContent("are about: infants.");
    expect(quote).toHaveTextContent("It is not the most recent one");
  });

  it("says that a substance of another name was not looked for", async () => {
    open(answered());

    fireEvent.click(await screen.findByText("Search the list"));
    const input = screen.getByLabelText(/Name of the substance/);
    fireEvent.change(input, { target: { value: "nitraté" } });
    expect(screen.getByText("1 line.")).toBeVisible();
    fireEvent.change(input, { target: { value: "glyphosate" } });
    expect(screen.getByText(/was not looked for in the period/)).toBeVisible();
  });
});

describe("a question to the public service", () => {
  it("is followed until its end", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const pending = { ...answered(), state: "pending", sheet: null, done: 1500, total: 3000 };
    serve({ [TOWN]: [town], [SHEET]: [pending, answered()] });
    render(<App config={config} />);

    expect(await screen.findByText(/1,500 of 3,000 measurements/)).toBeVisible();
    await act(() => vi.advanceTimersByTimeAsync(2500));
    expect(await screen.findByRole("article")).toBeVisible();
  });

  it.each([
    ["off", "This server does not ask Hub'Eau"],
    ["failed", "did not answer"],
    ["busy", "Too many requests"],
  ])("that is %s says so, with the last copy", async (state, words) => {
    open({ ...answered(), state } as SheetAnswer);

    expect(await screen.findByText(new RegExp(words))).toHaveTextContent(
      "last copy, of 1 December 2026",
    );
    expect(screen.getByRole("article")).toBeVisible();
  });

  it("that finds no town says so", async () => {
    serve({});
    render(<App config={config} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No result is published at this address",
    );
  });
});

describe("the page of another site", () => {
  it("only shows the card, with a link to the whole sheet", async () => {
    window.history.replaceState(null, "", "/embed#/35238");
    open(answered());

    await screen.findByRole("article");
    expect(screen.queryByText("What changed in the year")).toBeNull();
    expect(screen.queryByText("State of the service")).toBeNull();
    expect(screen.getByRole("link", { name: "Open the whole sheet" })).toHaveAttribute(
      "href",
      "/#/35238/035000001",
    );
  });
});
