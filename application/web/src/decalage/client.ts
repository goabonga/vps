// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the page asks to the api. The load curve is never part of it. */

import type { Kind } from "./habit";
import type { Colours, Energies, OffPeak, Prices, Range } from "./tariff";

export interface Grid {
  applies_from: string;
  next_change: string;
  read_on: string;
  source: string;
  source_url: string;
  decision: string;
  decision_url: string;
  powers: (Prices & { kva: number })[];
}

export interface TempoDays {
  first: string;
  last: string;
  white: string[];
  red: string[];
  source: string;
  source_url: string;
  licence: string;
}

export interface Reference {
  grid: Grid;
  tempo: TempoDays;
}

/** A month of a summary: the energies in whole Wh. */
export interface Month {
  month: string;
  slots: number;
  estimated: number;
  peak: number;
  off: number;
  tempo: Energies["tempo"];
}

export interface KeptHabit {
  kind: Kind;
  kwh: number;
  minutes: number;
  from: number;
  to: number;
  per_week: number;
  found: number;
  looked: number;
}

export interface Summary {
  version: 1;
  kva: number;
  off_peak: { winter: Range[]; summer: Range[] };
  before: Month[];
  after: Month[];
  habits: KeptHabit[];
  prices: Prices;
  grid: string;
  edited: boolean;
}

export interface KeptSummary {
  content: Summary;
  created_on: string;
  expires_on: string;
}

/** The status of an answer that is not a success, or 0 when the api cannot be reached. */
export class ApiError extends Error {
  constructor(readonly status: number) {
    super(`status ${status}`);
  }
}

async function call(url: string, options: RequestInit = {}): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new ApiError(0);
  }
  if (!response.ok) throw new ApiError(response.status);
  return response.status === 204 ? undefined : await response.json();
}

const withSecret = (secret: string) => ({ headers: { Authorization: `Bearer ${secret}` } });

export function fetchReference(apiUrl: string): Promise<Reference> {
  return call(`${apiUrl}/api/decalage/reference`) as Promise<Reference>;
}

export function keepSummary(
  apiUrl: string,
  summary: Summary,
): Promise<{ secret: string; expires_on: string }> {
  return call(`${apiUrl}/api/decalage/summaries`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(summary),
  }) as Promise<{ secret: string; expires_on: string }>;
}

export function readSummary(apiUrl: string, secret: string): Promise<KeptSummary> {
  return call(`${apiUrl}/api/decalage/summary`, withSecret(secret)) as Promise<KeptSummary>;
}

export async function deleteSummary(apiUrl: string, secret: string): Promise<void> {
  await call(`${apiUrl}/api/decalage/summary`, { method: "DELETE", ...withSecret(secret) });
}

/** The secret of a link is after its #, that a browser sends to nobody. */
export function secretIn(hash: string): string | undefined {
  return /^#(decalage_[A-Za-z0-9_-]{43})$/.exec(hash)?.[1];
}

/** The colour of each day that is known: the ones that are not listed are blue. */
export function coloursOf(tempo: TempoDays): Colours {
  const [white, red] = [new Set(tempo.white), new Set(tempo.red)];
  return (date) => {
    if (date < tempo.first || date > tempo.last) return undefined;
    return red.has(date) ? "red" : white.has(date) ? "white" : "blue";
  };
}

export function monthsOf(energies: Map<string, Energies>): Month[] {
  return [...energies].map(([month, one]) => ({
    month,
    slots: one.slots,
    estimated: Math.round(one.estimated),
    peak: Math.round(one.peak),
    off: Math.round(one.off),
    tempo: one.tempo.map(Math.round) as Energies["tempo"],
  }));
}

export function energiesIn({ slots, estimated, peak, off, tempo }: Month): Energies {
  return { slots, estimated, peak, off, total: peak + off, tempo };
}

export function summaryOf(
  before: Map<string, Energies>,
  after: Map<string, Energies>,
  settings: { kva: number; offPeak: OffPeak; prices: Prices; grid: string; edited: boolean },
  habits: KeptHabit[],
): Summary {
  const { kva, offPeak, prices, grid, edited } = settings;
  return {
    version: 1,
    kva,
    off_peak: { winter: offPeak.winter, summer: offPeak.summer },
    before: monthsOf(before),
    after: monthsOf(after),
    habits,
    prices: { base: prices.base, dual: prices.dual, tempo: prices.tempo },
    grid,
    edited,
  };
}
