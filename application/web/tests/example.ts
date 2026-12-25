// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Piece, Planting, View } from "../src/client";

export const KEY = `rebours_key_${"a".repeat(43)}`;

export function planting(values: Partial<Planting>): Planting {
  return {
    key: "c-1",
    line: "c",
    rank: 1,
    sow: "2027-05-03",
    plant: "2027-05-03",
    ready: "2027-08-02",
    free: "2027-08-09",
    until: "2027-08-09",
    latest: "2027-08-09",
    quarters: 4,
    first: "2027-08-02",
    last: "2027-08-09",
    late: 0,
    lost: 0,
    ...values,
  };
}

export function piece(values: Partial<Piece>): Piece {
  return {
    planting: "c-1",
    bed: "1",
    quarters: [0, 1, 2, 3],
    wanted: "2027-05-03",
    start: "2027-05-03",
    ready: "2027-08-02",
    free: "2027-08-09",
    until: "2027-08-09",
    state: "ok",
    by: null,
    ...values,
  };
}

/** Two weeks of baskets: the carrots are lost for the second one, the lettuces wait for a bed. */
export function view(): View {
  const line = { portion: 500, first: "2027-08-02", last: "2027-08-09", every: 1, tunnel: false };
  const method = {
    yield_grams: 4260,
    days: 91,
    nursery: 0,
    hold: 6,
    store: 4,
    continuous: false,
    start: "04-01",
    end: "08-15",
    sources: { yield_grams: "eurostat", days: "handbook", hold: "guess" } as const,
  };
  return {
    revision: 3,
    deleted_on: "2028-08-08",
    plan: {
      farm: {
        name: "Trial farm",
        first: "2027-08-02",
        last: "2027-08-09",
        baskets: 40,
        variety: 2,
        beds: 1,
        tunnel_beds: 0,
        bed_metres: 30,
        bed_centimetres: 80,
        margin: 15,
        last_frost: "04-20",
        first_frost: "10-20",
        tunnel_weeks: 4,
      },
      lines: [
        { id: "c", crop: "carrot", custom: {}, ...line },
        { id: "l", crop: "lettuce", custom: {}, ...line },
      ],
      changes: [
        {
          kind: "lost",
          id: "x",
          line: "c",
          rank: 1,
          planned: "2027-05-03",
          week: "2027-08-09",
          percent: 100,
        },
      ],
      now: "2027-07-05",
    },
    result: {
      now: "2027-07-05",
      baskets: [
        {
          week: "2027-08-02",
          items: [
            { line: "c", need: 20000, planned: 20000, expected: 20000, causes: [] },
            { line: "l", need: 20000, planned: 20000, expected: 20000, causes: [] },
          ],
          planned: { count: 2, state: "full" },
          expected: { count: 2, state: "full" },
        },
        {
          week: "2027-08-09",
          items: [
            {
              line: "c",
              need: 20000,
              planned: 20000,
              expected: 0,
              causes: [{ kind: "lost", planting: "c-1" }],
            },
            { line: "l", need: 20000, planned: 20000, expected: 20000, causes: [] },
          ],
          planned: { count: 2, state: "full" },
          expected: { count: 1, state: "thin" },
        },
      ],
      lines: [
        { id: "c", method },
        { id: "l", method },
      ],
      plantings: [
        planting({}),
        planting({ key: "l-1", line: "l", sow: "2027-04-05", plant: "2027-05-17", quarters: 2 }),
      ],
      planned: [piece({}), piece({ planting: "l-1", bed: "1", by: "c-1", quarters: [0, 1] })],
      actual: [
        piece({}),
        piece({
          planting: "l-1",
          quarters: [0, 1],
          wanted: "2027-05-17",
          start: "2027-05-31",
          by: "c-1",
        }),
      ],
      load: [{ week: "2027-05-17", open: 6, tunnel: 0 }],
      orphans: [],
      advice: {
        again: [
          {
            line: "c",
            missing: ["2027-08-09"],
            sowing: {
              sow: "2027-07-05",
              plant: "2027-07-05",
              ready: "2027-08-09",
              weeks: ["2027-08-09"],
              quarters: 3,
              empty: 4,
            },
          },
        ],
        others: [],
      },
    },
  };
}
