// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Check, Log } from "./client";

const check = (
  id: number,
  day: string,
  version: string,
  errors: string[],
  warnings: string[],
): Check => ({
  id: String(id),
  at: `2026-${day}T09:00:00+01:00`,
  version,
  kind: "factur-x",
  errors,
  warnings,
});

/** An invented tool, to show what a logbook looks like. The last check comes first. */
export const SAMPLE: Log = {
  name: "Billetto, our own module",
  deleted_on: "2027-12-20",
  titles: {
    "BR-CO-14": "Total VAT",
    "BR-CO-15": "Total with VAT",
    "RV-FACE-BT-115": "Amount due: PDF and XML differ",
    "RV-ADDRESS": "The electronic addresses for invoices",
    "RV-MENTION": "A mandatory mention not found",
  },
  checks: [
    check(9, "12-20", "2.5", ["RV-FACE-BT-115"], []),
    check(8, "12-18", "2.5", [], []),
    check(7, "12-17", "2.5", ["RV-FACE-BT-115"], []),
    check(6, "12-11", "2.4", ["RV-FACE-BT-115"], ["RV-MENTION"]),
    check(5, "12-09", "2.4", [], ["RV-MENTION"]),
    check(4, "12-04", "2.4", ["BR-CO-14", "BR-CO-15"], ["RV-MENTION"]),
    check(3, "11-27", "2.3", ["BR-CO-14", "BR-CO-15"], ["RV-ADDRESS", "RV-MENTION"]),
    check(2, "11-25", "2.3", [], ["RV-ADDRESS", "RV-MENTION"]),
    check(1, "11-24", "2.3", ["BR-CO-14", "BR-CO-15"], ["RV-ADDRESS", "RV-MENTION"]),
  ],
};
