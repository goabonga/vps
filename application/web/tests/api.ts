// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { vi } from "vitest";

import type { Change, Finding, Skipped, Space, Version, VersionSummary } from "../src/client";

export const KEY = "sillage_key_" + "k".repeat(43);
export const PRODUCT = "11111111-1111-4111-8111-111111111111";
export const VERSION = "22222222-2222-4222-8222-222222222222";
export const OTHER = "33333333-3333-4333-8333-333333333333";

export const summary = (changes: Partial<VersionSummary> = {}): VersionSummary => ({
  id: VERSION,
  name: "2.0",
  shipped_on: "2025-11-04",
  supported_until: null,
  customers: 6,
  components: 12,
  skipped: 1,
  waiting: false,
  asked: false,
  checked_at: "2026-12-01T01:00:00Z",
  found: 2,
  open: { high: 1 },
  known_at_shipping: 0,
  months: [{ month: "2026-03", severity: "high", count: 2, open: 1 }],
  ...changes,
});

export const finding = (changes: Partial<Finding> = {}): Finding & { later: boolean } => ({
  key: "CVE-2026-0001",
  names: ["CVE-2026-0001", "GHSA-aaaa-bbbb-cccc"],
  summary: "A <b>loop</b> without an end",
  severity: { level: "high", origin: "source", source: "GHSA", score: 7.5, vector: "" },
  sources: [{ id: "GHSA-aaaa-bbbb-cccc", name: "GitHub Advisory Database", licence: "CC-BY-4.0" }],
  published: "2026-03-02T00:00:00Z",
  found_at: "2026-03-03T01:00:00Z",
  components: [{ ecosystem: "npm", package: "left", version: "1.0.0", fixed: ["1.0.1"] }],
  status: "undecided",
  open: true,
  later: true,
  history: [],
  ...changes,
});

export const space = (versions = [summary(), summary({ id: OTHER, name: "1.0" })]): Space => ({
  name: "Workshop",
  deleted_on: "2027-12-24",
  osv: { answered_at: "2026-12-01T01:00:00Z", outage_at: null },
  products: [
    { id: PRODUCT, name: "Kiosk", demo: false, private_prefixes: ["@workshop/"], versions },
  ],
});

type Skips = { skipped: Skipped[] };

/** As the api answers it: there, the components that are not checked are in "skipped". */
export const version = (
  changes: Partial<Version> = {},
): Omit<Version, "skipped" | "skipped_list"> & Skips => ({
  ...summary(),
  product: { id: PRODUCT, name: "Kiosk", demo: false, private_prefixes: [] },
  format: "CycloneDX 1.6",
  digest: "a".repeat(64),
  uploaded_at: "2025-11-04T10:00:00Z",
  skipped: [{ name: "@workshop/core", version: "1.0", reason: "private" }],
  findings: [
    finding(),
    finding({ key: "CVE-2026-0002", names: ["CVE-2026-0002"], summary: "Another one" }),
    finding({
      key: "CVE-2026-0003",
      status: "fixed",
      open: false,
      history: [
        {
          status: "fixed",
          justification: "",
          detail: "Updated",
          fixed_in: "2.1",
          author: "team",
          at: "2026-04-01T10:00:00Z",
        },
      ],
    }),
  ],
  ...(changes as object),
});

export const change = (changes: Partial<Change> = {}): Change => ({
  ...finding(),
  kind: "new",
  at: "2026-12-23T01:00:00Z",
  product: { id: PRODUCT, name: "Kiosk", demo: false, private_prefixes: [] },
  previous: null,
  versions: [{ id: VERSION, name: "2.0", customers: 6, status: "undecided" }],
  ...changes,
});

type Answer = { status?: number; body?: unknown };

/** An api that answers what a test gives, by method and path, and 503 to the rest. */
export function serve(answers: Record<string, unknown>) {
  const calls: { method: string; path: string; body: unknown; authorization: string | null }[] = [];
  vi.stubGlobal("fetch", (address: string, init: RequestInit = {}) => {
    const url = new URL(address, "http://page.test");
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    calls.push({
      method,
      path: url.pathname + url.search,
      body,
      authorization: new Headers(init.headers).get("authorization"),
    });
    const found = answers[`${method} ${url.pathname}`];
    const answer: Answer =
      found === undefined
        ? { status: 503, body: { detail: { code: "unavailable", message: "" } } }
        : typeof (found as Answer).status === "number"
          ? (found as Answer)
          : { body: found };
    const status = answer.status ?? 200;
    return Promise.resolve(
      new Response(status === 204 ? null : JSON.stringify(answer.body), { status }),
    );
  });
  return calls;
}

export const running = {
  "GET /api/health": { status: "ok" },
  "GET /api/version": { version: "9.9.9" },
};

export const full = {
  ...running,
  "GET /api/sillage/space": space(),
  "GET /api/sillage/changes": [change()],
  [`GET /api/sillage/versions/${VERSION}`]: version(),
  [`GET /api/sillage/products/${PRODUCT}/tokens`]: [
    { id: OTHER, name: "CI", created_at: "2026-01-01T00:00:00Z", used_at: null },
  ],
};
