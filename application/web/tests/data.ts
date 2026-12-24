// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Building, Explained, Handover, Log, Shares } from "../src/client";

export const SECRET = `mc_edit_${"s".repeat(43)}`;

export const building: Building = {
  name: "12 rue Haute",
  example: false,
  editor: true,
  expires_on: "2029-12-23",
};

export const shares: Shares = {
  lots: [
    { id: 1, name: "Lower" },
    { id: 2, name: "Upper" },
  ],
  keys: [
    { id: 3, name: "General", total: 1000, shares: [333, 667], sum: 1000 },
    { id: 4, name: "Wrong", total: 1000, shares: [333, 665], sum: 998 },
  ],
};

const line = { company: "", paper: "", note: "" };

export const log: Log = {
  today: "2026-12-24",
  entries: [
    {
      ...line,
      id: "00000000-0000-0000-0000-000000000001",
      kind: "work",
      part: "roof",
      title: "New roof",
      company: "Toits & Fils",
      paper: "Red folder",
      received_on: "2020-01-10",
      guarantees: ["ten_year"],
      damage_insurance: "",
      guarantees_until: [{ guarantee: "ten_year", until: "2030-01-10", runs: true }],
    },
    {
      ...line,
      id: "00000000-0000-0000-0000-000000000002",
      kind: "check",
      part: "lift",
      title: "Inspection of the lift",
      every: 60,
      done_on: ["2021-11-24"],
      next_on: "2026-11-24",
    },
  ],
  due: [
    {
      entry: "00000000-0000-0000-0000-000000000002",
      what: "check",
      on: "2026-11-24",
      days: -30,
    },
    {
      entry: "00000000-0000-0000-0000-000000000001",
      what: "ten_year",
      on: "2030-01-10",
      days: 1113,
    },
  ],
};

export const explained: Explained = {
  spent_on: "2026-12-24",
  label: "Tiles",
  company: "",
  paper: "",
  part: "roof",
  cents: 1001,
  key_name: "General",
  total: 1000,
  left: 1,
  parts: [
    { lot: 1, name: "Lower", share: 333, cents: 333, remainder: 333, extra: false },
    { lot: 2, name: "Upper", share: 667, cents: 668, remainder: 667, extra: true },
  ],
};

export const handover: Handover = {
  format: "main-courante",
  version: 1,
  exported_on: "2026-12-24",
  name: "12 rue Haute",
  shares: {
    lots: shares.lots,
    keys: [{ id: 3, name: "General", total: 1000, shares: [333, 667] }],
  },
  entries: [],
  expenses: [
    {
      spent_on: "2026-12-24",
      label: "Tiles",
      company: "",
      paper: "",
      part: "roof",
      cents: 1001,
      key_name: "General",
      parts: [
        { lot: 1, name: "Lower", share: 333, cents: 333 },
        { lot: 2, name: "Upper", share: 667, cents: 668 },
      ],
    },
  ],
};
