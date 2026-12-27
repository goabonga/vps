// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { vi } from "vitest";

import type { Availability, Crate, Loan, Shed } from "../src/client";

export const KEY = `remise_key_${"a".repeat(43)}`;
export const TAG = `remise_crate_${"b".repeat(43)}`;
export const LOAN = "11111111-1111-4111-8111-111111111111";
export const CHAIRS = "22222222-2222-4222-8222-222222222222";
export const HANDOVER = "33333333-3333-4333-8333-333333333333";

export const loan: Loan = {
  id: LOAN,
  borrower: "Judo club",
  contact: "Lina",
  phone: "06 39 98 70 11",
  first_day: "2026-06-05",
  last_day: "2026-06-08",
  state: "promised",
  lines: [{ item_id: CHAIRS, asked: 60, held: 60, went: null }],
  handovers: [],
};

export const shed: Shed = {
  name: "The shed",
  example: false,
  today: "2026-06-04",
  deleted_on: "2027-06-04",
  items: [{ id: CHAIRS, name: "Chairs", stock: 100, taken: [], holds: [], crates: [] }],
  loans: [loan],
  shortages: [],
};

export const availability: Availability = {
  first_day: "2026-06-05",
  last_day: "2026-06-08",
  items: [
    {
      item_id: CHAIRS,
      stock: 100,
      free: 40,
      days: [40, 40, 40, 100],
      why: [
        {
          kind: "promised",
          quantity: 60,
          loan_id: LOAN,
          borrower: "Judo club",
          first_day: "2026-06-05",
          last_day: "2026-06-07",
        },
      ],
    },
  ],
};

export const crate: Crate = {
  shed: "The shed",
  item: "Chairs",
  label: "Trolley A",
  waiting: [
    {
      id: HANDOVER,
      kind: "departure",
      borrower: "Judo club",
      last_day: "2026-06-08",
      lines: [{ item: "Chairs", asked: 60, went: 58 }],
      note: "",
    },
  ],
};

export interface Sent {
  method: string;
  path: string;
  body: unknown;
  secret: string | undefined;
}

/** What each route answers: a body, or a status and a refusal. undefined: no network. */
export type Answers = Record<string, unknown>;

/** An api of a few answers, by "GET /shed". It keeps what it was sent. */
export function serve(answers: Answers): Sent[] {
  const sent: Sent[] = [];
  vi.stubGlobal("fetch", (url: string, options: RequestInit = {}) => {
    const method = options.method ?? "GET";
    const path = new URL(url, "http://page.test").pathname.replace("/api/remise", "");
    const headers = options.headers as Record<string, string> | undefined;
    if (method !== "GET") {
      const body: unknown = options.body ? JSON.parse(options.body as string) : undefined;
      sent.push({ method, path, body, secret: headers?.Authorization });
    }
    const name = `${method} ${path}`;
    if (name in answers && answers[name] === undefined) {
      return Promise.reject(new TypeError("no network"));
    }
    const answer = answers[name] ?? (method === "GET" ? undefined : {});
    if (answer instanceof Response) {
      return Promise.resolve(answer.clone());
    }
    return Promise.resolve(
      new Response(JSON.stringify(answer ?? {}), { status: answer === undefined ? 503 : 200 }),
    );
  });
  return sent;
}

export function refusal(status: number, detail: unknown): Response {
  return new Response(JSON.stringify({ detail }), { status });
}
