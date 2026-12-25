// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** A copy of what the api answers, with round prices. */

import type { Reference } from "../../src/decalage/client";
import type { Prices } from "../../src/decalage/tariff";

const base = { subscription: 200, kwh: 0.2 };
const dual = { subscription: 200, peak: 0.22, off: 0.15 };
const tempo: Prices["tempo"] = { subscription: 200, kwh: [0.16, 0.13, 0.19, 0.15, 0.7, 0.16] };

export const reference: Reference = {
  grid: {
    applies_from: "2026-08-01",
    next_change: "2100-02-01",
    read_on: "2026-12-24",
    source: "The regulator",
    source_url: "https://prices.test/",
    decision: "decision",
    decision_url: "https://decision.test/",
    powers: [
      { kva: 3, base, dual, tempo: null },
      { kva: 6, base, dual, tempo },
      { kva: 9, base, dual, tempo },
      { kva: 18, base: null, dual, tempo },
    ],
  },
  tempo: {
    first: "2023-09-01",
    last: "2026-12-24",
    white: ["2026-01-13"],
    red: ["2026-01-12"],
    source: "The network",
    source_url: "https://days.test/",
    licence: "Licence Ouverte 2.0",
  },
};
