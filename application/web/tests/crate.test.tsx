// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { type Answers, HANDOVER, LOAN, TAG, crate } from "./api";
import { expectAccessible, open, openShed, press, write } from "./page";

describe("the code of a crate", () => {
  it("has labels with a code for each crate", async () => {
    openShed(
      "labels",
      {},
      {
        "GET /labels": [{ id: LOAN, label: "Trolley A", item: "Chairs", tag: TAG }],
      },
    );

    const code = await screen.findByRole("img", { name: "QR code of Trolley A" });
    expect(code.querySelector("path")?.getAttribute("d")?.length).toBeGreaterThan(5000);
    await expectAccessible();
  });

  it("shows the count, and signs it", async () => {
    const sent = open(`#/c/${TAG}`, { "GET /crate": crate });
    expect(await screen.findByText("58 of 60 promised")).toBeVisible();
    await expectAccessible();

    write("Your first and last name", "Lina");
    write(/Do you disagree/, "A bent leg");
    press("I sign this count");

    expect(await screen.findByText("Signed. Thank you, Lina.")).toBeVisible();
    expect(sent).toEqual([
      {
        method: "POST",
        path: `/crate/${HANDOVER}/sign`,
        body: { signer: "Lina", remark: "A bent leg" },
        secret: `Bearer ${TAG}`,
      },
    ]);
  });

  it("waits for the keeper", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers: Answers = { "GET /crate": { ...crate, waiting: [] } };
    open(`#/c/${TAG}`, answers);
    expect(await screen.findByText("Nothing to sign for now")).toBeVisible();

    answers["GET /crate"] = crate;
    await act(() => vi.advanceTimersByTimeAsync(5_000));

    expect(await screen.findByText("You are taking")).toBeVisible();
    vi.useRealTimers();
  });

  it("does not let somebody sign for another", async () => {
    const other = { ...crate.waiting[0], id: LOAN, borrower: "Choir" };
    open(`#/c/${TAG}`, { "GET /crate": { ...crate, waiting: [...crate.waiting, other] } });

    expect(await screen.findByText("Who are you signing for?")).toBeVisible();
    expect(screen.queryByText(/58/)).toBeNull();
    press("Choir");
    expect(screen.getByText("You are taking")).toHaveTextContent("Choir");
  });
});
