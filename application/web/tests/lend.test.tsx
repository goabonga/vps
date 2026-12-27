// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CHAIRS, KEY, LOAN, refusal } from "./api";
import { expectAccessible, openShed, press, write } from "./page";

describe("lending", () => {
  it("promises what is free, for a name", async () => {
    const sent = openShed("lend");
    expect(await screen.findByText("40")).toBeVisible();
    await expectAccessible();

    press("+10, Chairs");
    press("One more, Chairs");
    press("For whom?");
    write("Association or service", "Choir");
    await expectAccessible();
    press("Promise");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].method).toBe("PUT");
    expect(sent[0].path).toMatch(/^\/loans\/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-/);
    expect(sent[0].secret).toBe(`Bearer ${KEY}`);
    expect(sent[0].body).toEqual({
      borrower: "Choir",
      contact: "",
      phone: "",
      first_day: "2026-06-05",
      last_day: "2026-06-08",
      lines: [{ item_id: CHAIRS, count: 11 }],
    });
    await waitFor(() => expect(location.hash).toContain("/loan/"));
  });

  it("does not promise more than what is free, and says why", async () => {
    openShed("lend");
    await screen.findByText("40");

    write("Number, Chairs", "52");

    expect(screen.getByRole("button", { name: "For whom?" })).toBeDisabled();
    expect(screen.getByText("12 too many on Friday 5 June.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Judo club" })).toHaveAttribute(
      "href",
      `#/r/${KEY}/loan/${LOAN}`,
    );
  });

  it("sends the same request again when the network was lost", async () => {
    let lost = true;
    const sent = openShed("lend");
    const answer = fetch;
    vi.stubGlobal("fetch", async (url: string, options: RequestInit) => {
      const response = await answer(url, options);
      if (options.method === "PUT" && lost) {
        lost = false;
        throw new TypeError("no network");
      }
      return response;
    });
    await screen.findByText("40");
    press("One more, Chairs");
    press("For whom?");
    write("Association or service", "Choir");
    press("Promise");
    expect(await screen.findByRole("alert")).toHaveTextContent("No network");
    press("Promise");

    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]).toEqual(sent[0]);
  });

  it("says how many are left when somebody else was faster", async () => {
    const detail = { code: "not_enough", items: [{ item_id: CHAIRS, free: 3, wanted: 10 }] };
    const sent = openShed("lend");
    const answer = fetch;
    vi.stubGlobal("fetch", async (url: string, options: RequestInit) => {
      const response = await answer(url, options);
      return options.method === "PUT" ? refusal(409, detail) : response;
    });
    await screen.findByText("40");
    press("+10, Chairs");
    press("For whom?");
    write("Association or service", "Choir");
    press("Promise");

    expect(await screen.findByRole("alert")).toHaveTextContent("Chairs: 3 free");
    expect(sent).toHaveLength(1);
  });
});
