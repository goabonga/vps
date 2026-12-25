// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CHAIRS, HANDOVER, LOAN, loan } from "./api";
import { expectAccessible, openShed, press, write } from "./page";

describe("a loan", () => {
  it("leaves as it was promised, unless less is counted", async () => {
    const sent = openShed(`loan/${LOAN}`);
    await screen.findByRole("heading", { name: "Judo club" });
    await expectAccessible();

    press("One less, Chairs");
    press("It is leaving");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].path).toBe(`/loans/${LOAN}/departure`);
    expect(sent[0].body).toMatchObject({ lines: [{ item_id: CHAIRS, count: 59 }], note: "" });
  });

  it("comes back well, but for what is said", async () => {
    const out = {
      ...loan,
      state: "out" as const,
      lines: [{ item_id: CHAIRS, asked: 60, held: 60, went: 60 }],
    };
    const sent = openShed(`loan/${LOAN}`, { loans: [out] });
    await screen.findByText("Count at the return");

    write("Number, Broken, Chairs", "3");
    write("Number, Not back yet, Chairs", "500");
    write("Number, Not back yet, Chairs", "7");
    await expectAccessible();
    press("Save the return");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].body).toMatchObject({
      lines: [{ item_id: CHAIRS, good: 50, dirty: 0, broken: 3, missing: 0 }],
    });
  });

  it("is signed on this phone when no crate has a code", async () => {
    const handover = {
      id: HANDOVER,
      kind: "departure" as const,
      lines: [{ item: "Chairs", asked: 60, went: 58 }],
      note: "",
      done_at: "2026-06-05T08:00:00+00:00",
      open: true,
      signed_at: null,
      signer: "",
      signed_on: "",
      remark: "",
    };
    const sent = openShed(`loan/${LOAN}`, {
      loans: [{ ...loan, state: "out", handovers: [handover] }],
    });
    expect(await screen.findByText(/No crate/)).toBeVisible();
    press("Sign on this phone");
    write("Your first and last name", "Lina");
    press("I sign this count");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].path).toBe(`/handovers/${HANDOVER}/sign`);
    expect(sent[0].body).toEqual({ signer: "Lina", remark: "" });
  });

  it("asks twice before it is cancelled", async () => {
    const sent = openShed(`loan/${LOAN}`);
    await screen.findByRole("heading", { name: "Judo club" });

    press("Cancel the promise");
    expect(sent).toHaveLength(0);
    press("Yes, cancel this promise");

    await waitFor(() => expect(sent[0]?.path).toBe(`/loans/${LOAN}/cancel`));
  });
});
