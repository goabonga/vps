// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import type { Episode, Reading, Sheet, SheetAnswer, Substance, TownAnswer } from "../src/client";

const READY = {
  state: "ready",
  fetched_at: "2026-12-01T10:00:00Z",
  done: 0,
  total: 0,
  example: false,
} as const;

export const town: TownAnswer = {
  ...READY,
  code: "35238",
  name: "Rennes",
  department: "35",
  networks: [{ code: "035000001", name: "BOURG", districts: [] }],
};

export function reading(changed: Partial<Reading> = {}): Reading {
  return {
    point: "",
    day: "2026-10-01",
    text: "20",
    kind: "value",
    limit: "within",
    reference: "none",
    count: 1,
    quantified: 1,
    missing: 0,
    ...changed,
  };
}

export function episode(changed: Partial<Episode> = {}): Episode {
  return {
    point: "",
    threshold: "limit",
    first: "2026-09-01",
    before: "2026-08-01",
    last: "2026-10-01",
    back: null,
    count: 2,
    worst: "61",
    ...changed,
  };
}

export function substance(changed: Partial<Substance> = {}): Substance {
  return {
    code: "NO3",
    name: "Nitrates (en NO3)",
    english: "Nitrates (as NO3)",
    unit: "mg/L",
    limit: "50 mg/L",
    reference: "",
    limit_bound: { low: null, high: 50, unit: "mg/L" },
    reference_bound: null,
    readings: [reading()],
    episodes: [],
    changes: [],
    series: [],
    ...changed,
  };
}

export function sheet(changed: Partial<Sheet> = {}): Sheet {
  return {
    code: "035000001",
    name: "BOURG",
    operator: "AURE WATER",
    first: "2025-10-01",
    last: "2026-10-01",
    searched_from: "2021-10-01",
    samples: 12,
    points: [
      { id: "", name: "", share: "", samples: 10, last: "2026-10-01" },
      { id: "U1", name: "USINE", share: "30 %", samples: 2, last: "2026-09-01" },
    ],
    conclusions: [
      {
        id: "S1",
        day: "2026-10-01",
        point: "",
        town: "RENNES",
        text: "Eau confor me aux exigences.",
        flags: ["C", "C", "C", "C"],
        mentions: [],
        measures: 7,
      },
    ],
    usage: null,
    outside_limits: 0,
    outside_references: 0,
    substances: [substance()],
    watched: [
      { key: "nitrates", code: "NO3", older: null, unit: "" },
      { key: "lead", code: null, older: null, unit: "" },
      {
        key: "pfas",
        code: null,
        older: reading({ day: "2023-05-04", text: "<0,1", kind: "below" }),
        unit: "µg/L",
      },
    ],
    ...changed,
  };
}

export function answered(changed: Partial<Sheet> = {}): SheetAnswer {
  return { ...READY, sheet: sheet(changed) };
}
