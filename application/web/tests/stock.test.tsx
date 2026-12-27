// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HANDOVER, shed } from "./api";
import { expectAccessible, openShed, press } from "./page";

describe("the equipment", () => {
  it("comes back from what was aside", async () => {
    const hold = {
      id: HANDOVER,
      quantity: 6,
      reason: "dirty" as const,
      since: "2026-06-01",
      until: null,
      note: "",
    };
    const sent = openShed("equipment", { items: [{ ...shed.items[0], holds: [hold] }] });
    await screen.findByText(/To clean or to dry: 6/);
    await expectAccessible();

    press("One less, to take back");
    press("Good again");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].body).toEqual({ held: 6, quantity: 5, gone: false });
  });
});
