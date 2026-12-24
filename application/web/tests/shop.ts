// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { vi } from "vitest";

import type { Account, Catalogue, Solution, Subscription } from "../src/api";

/** What the tests say of a solution: its last version comes first, as the api gives them. */
export function solution(slug: string, free: boolean, ...numbers: string[]): Solution {
  return {
    slug,
    title: `Title of ${slug}`,
    summary: "A summary.",
    free,
    license: "MIT",
    contents: ["A playbook"],
    requirements: ["Ansible"],
    versions: numbers.map((number) => ({
      number,
      published_at: "2026-12-24T10:00:00+00:00",
      changelog: `- What changes in ${number}.`,
      size: 32_000,
      sha256: "ab".repeat(32),
      signature: "-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n",
      file_name: `${slug}-${number}.zip`,
      files: ["harden.yml"],
      docs: [
        { slug: "installation", title: "Installation" },
        { slug: "settings", title: "Settings" },
      ],
    })),
  };
}

export const catalogue: Catalogue = {
  offer: {
    month: 1900,
    year: 19000,
    currency: "eur",
    note: "Example prices.",
    terms_version: "2026-12-24",
    grace_days: 7,
  },
  open: { accounts: true, payment: true },
  signers: ["ssh-ed25519 AAAAkey publisher"],
  solutions: [
    solution("k3s-server", false, "1.10.0", "1.9.0", "1.0.0"),
    solution("ubuntu-server", true, "1.0.0"),
  ],
};

export function account(changes: Partial<Subscription> = {}, rest: Partial<Account> = {}): Account {
  return {
    email: "you@customer.example",
    subscription: {
      state: "active",
      opens: true,
      until: "2027-01-24T10:00:00+00:00",
      period: "month",
      started_at: "2026-12-24T10:00:00+00:00",
      order: "0b0e",
      may_withdraw: false,
      must_ask_delivery: false,
      ...changes,
    },
    downloads: [],
    tokens: [],
    ...rest,
  };
}

export const nobody = account({ state: "none", opens: false, until: null, period: null });

type Answer = unknown | (() => unknown);

/** An error of the api, in place of an answer. */
export class Refusal {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string) {
    this.status = status;
    this.code = code;
  }
}

/** Answers "GET /account" and the like. What is not given is away, but for the catalogue. */
export function serve(answers: Record<string, Answer>) {
  const all: Record<string, Answer> = {
    "GET /catalogue": catalogue,
    "GET /api/health": { status: "ok" },
    "GET /api/version": { version: "9.9.9" },
    ...answers,
  };
  const fetchMock = vi.fn((url: string, options: RequestInit = {}) => {
    const path = new URL(url, "http://page.test").pathname.replace("/api/chevetre", "");
    const answer = all[`${options.method ?? "GET"} ${path}`];
    const body: unknown = typeof answer === "function" ? (answer as () => unknown)() : answer;
    if (body instanceof Refusal) {
      const detail = { detail: { code: body.code, message: "" } };
      return Promise.resolve(new Response(JSON.stringify(detail), { status: body.status }));
    }
    return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 503 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  /** What the page sent to a route. */
  const sent = (method: string, path: string): unknown[] =>
    fetchMock.mock.calls
      .filter(([url, options]) => url.endsWith(path) && options?.method === method)
      .map(([, options]) => JSON.parse(String(options?.body ?? "null")) as unknown);
  return { fetchMock, sent };
}
