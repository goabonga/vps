// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import pkg from "../package.json";
import { CHAIRS, HANDOVER, KEY, LOAN, loan, refusal, shed } from "./api";
import { expectAccessible, open, openShed, press } from "./page";

const running = { "GET /api/health": { status: "ok" }, "GET /api/version": { version: "9.9.9" } };

describe("the front page", () => {
  it("shows the health and the versions of the services", async () => {
    open("", running);

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
    await expectAccessible();
  });

  it("says when the api does not answer", async () => {
    open("", {});

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
  });

  it("opens the example in one click", async () => {
    open("", {
      ...running,
      "POST /sheds/example": { key: KEY },
      "GET /shed": { ...shed, example: true },
    });

    press("Open the example");

    expect(await screen.findByText(/An example/)).toBeVisible();
    expect(location.hash).toBe(`#/r/${KEY}/today`);
  });
});

describe("the day", () => {
  it("shows first what is wrong, and who to call", async () => {
    const late = { ...loan, id: HANDOVER, state: "late" as const, last_day: "2026-06-02" };
    openShed("today", {
      loans: [{ ...late, borrower: "Petanque club" }, loan],
      shortages: [{ item_id: CHAIRS, first_day: "2026-06-06", count: 12, loans: [LOAN] }],
    });

    const danger = (await screen.findByText(/Promises in danger/)).closest("section")!;
    expect(danger).toHaveTextContent("Short of 12 × Chairs from Saturday 6 June.");
    expect(within(danger).getByText("Judo club")).toBeVisible();
    const overdue = screen.getByText(/^Late/).closest("section")!;
    expect(overdue).toHaveTextContent("late for 2 days");
    expect(within(overdue).getByRole("link", { name: /Call Lina/ })).toHaveAttribute(
      "href",
      "tel:0639987011",
    );
    expect(screen.getByRole("link", { name: /Today/ })).toHaveTextContent("2 to settle");
    await expectAccessible();
  });

  it("says when the link opens nothing", async () => {
    open(`#/r/${KEY}`, { "GET /shed": refusal(401, { code: "unknown_link" }) });

    expect(await screen.findByRole("alert")).toHaveTextContent("This link opens nothing");
  });
});
