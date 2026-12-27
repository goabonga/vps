// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { vi } from "vitest";

import type { Answer, Finding, Notice, Profile, Understood } from "../src/client";

/** Invented notices, in the shape that the api gives. */
export const PROFILE: Profile = {
  trades: ["plumbing"],
  postcode: "49000",
  town: "Angers",
  radius: 35,
  turnover: 480000,
  qualifications: [],
  refused: ["swimming pool"],
};

export const UNDERSTOOD: Understood = {
  ...PROFILE,
  said: { trades: "plumber", postcode: "Angers" },
  namesakes: [],
};

export function finding(code: string, level: Finding["level"], values = {}, quote = ""): Finding {
  return { code, level, values, quote };
}

export function notice(id: string, values: Partial<Notice> = {}): Notice {
  return {
    id,
    title: `Rénovation de l’école ${id}`,
    buyer: "Commune de Val-Lorème",
    published: "2027-01-04",
    deadline: "2027-01-29T11:00:00Z",
    days: 25,
    group: "evening",
    reason: "",
    near: false,
    kilometres: 7,
    findings: [
      finding("trade-named", "ok", { lot: "6", trade: "Plumbing, heating, ventilation" }),
      finding("deadline", "ok", { days: 25 }),
    ],
    tasks: [{ code: "rules", quote: "" }],
    lots: [
      { number: "5", title: "Électricité", amount: 61000, mine: false },
      { number: "6", title: "Plomberie", amount: 118000, mine: true },
    ],
    documents: "https://achats.example/dce",
    new: false,
    ...values,
  };
}

export const ANSWER: Answer = {
  stages: [
    { code: "open", count: 1898 },
    { code: "area", count: 34 },
    { code: "trade", count: 9 },
    { code: "possible", count: 5 },
    { code: "evening", count: 1 },
  ],
  evening: [notice("27-1")],
  ask: [
    notice("27-2", {
      group: "ask",
      lots: [{ number: "2", title: "Chauffage", amount: null, mine: true }],
      findings: [finding("visit-gone", "ask", {}, "Visite obligatoire le 2 janvier")],
    }),
  ],
  near: [
    notice("27-3", {
      group: "out",
      reason: "place-site",
      near: true,
      kilometres: 42,
      findings: [finding("place-site", "out", { kilometres: 42, radius: 35 })],
    }),
    notice("27-4", {
      group: "out",
      reason: "refused",
      near: true,
      findings: [finding("refused", "out", { word: "swimming pool" })],
    }),
  ],
  reasons: { "trade-none": 25 },
  others: [notice("27-5", { group: "out", findings: [finding("trade-none", "out", { lots: 8 })] })],
};

export const READING = { done_at: new Date().toISOString(), failing: false };
export const TRADES = [
  { slug: "plumbing", label: "Plumbing, heating, ventilation" },
  { slug: "painting", label: "Painting, wall coverings" },
];
export const RUNNING = {
  "GET /api/health": { status: "ok" },
  "GET /api/version": { version: "9.9.9" },
  "GET /api/veillee/trades": TRADES,
};

/** What was asked, with its body. */
export interface Call {
  route: string;
  body: unknown;
  authorization: string | null;
}

/** Answers each route with a body, a status, or an error 503 when it has none. */
export function serve(routes: Record<string, unknown>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", (url: string, options: RequestInit = {}) => {
    const route = `${options.method ?? "GET"} ${new URL(url, "http://page.test").pathname}`;
    calls.push({
      route,
      body: options.body ? JSON.parse(options.body as string) : undefined,
      authorization: new Headers(options.headers).get("Authorization"),
    });
    const answer = routes[route];
    if (typeof answer === "number") {
      const body = answer === 204 ? null : JSON.stringify({ detail: { code: "x", message: "x" } });
      return Promise.resolve(new Response(body, { status: answer }));
    }
    return Promise.resolve(
      new Response(JSON.stringify(answer ?? {}), { status: answer ? 200 : 503 }),
    );
  });
  return calls;
}
