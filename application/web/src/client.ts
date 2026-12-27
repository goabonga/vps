// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

/** What the api answers, as vps_api/carafe describes it. */
export type State = "ready" | "pending" | "failed" | "off" | "busy";
export type Verdict = "above" | "within" | "undecided" | "none";
export type Kind = "value" | "below" | "over" | "found" | "absent" | "text" | "missing";
export type Threshold = "limit" | "reference";

export interface FoundTown {
  code: string;
  name: string;
  department: string;
}

export interface Network {
  code: string;
  name: string;
  districts: string[];
}

export interface Answer {
  state: State;
  fetched_at: string | null;
  done: number;
  total: number;
  example: boolean;
}

export interface TownAnswer extends Answer, FoundTown {
  networks: Network[] | null;
}

export interface Bound {
  low: number | null;
  high: number | null;
  unit: string;
}

export interface Point {
  id: string;
  name: string;
  share: string;
  samples: number;
  last: string;
}

export interface Conclusion {
  id: string;
  day: string;
  point: string;
  town: string;
  text: string;
  flags: string[];
  /** What the words of the text are about, when they may concern its readers. */
  mentions: string[];
  measures: number;
}

export interface Reading {
  point: string;
  day: string;
  text: string;
  kind: Kind;
  limit: Verdict;
  reference: Verdict;
  count: number;
  quantified: number;
  missing: number;
}

export interface Dot {
  day: string;
  point: string;
  text: string;
  kind: Kind;
  number: number | null;
  limit: Verdict;
  reference: Verdict;
}

export interface Episode {
  point: string;
  threshold: Threshold;
  first: string;
  before: string | null;
  last: string;
  back: string | null;
  count: number;
  worst: string;
}

export interface Change {
  point: string;
  threshold: Threshold;
  day: string;
  before: string;
  after: string;
}

export interface Substance {
  code: string;
  /** The official name, in French. */
  name: string;
  /** Ours, empty when there is none. */
  english: string;
  unit: string;
  limit: string;
  reference: string;
  limit_bound: Bound | null;
  reference_bound: Bound | null;
  readings: Reading[];
  episodes: Episode[];
  changes: Change[];
  series: Dot[];
}

export interface Watched {
  key: string;
  code: string | null;
  older: Reading | null;
  unit: string;
}

export interface Sheet {
  code: string;
  name: string;
  operator: string;
  first: string;
  last: string;
  searched_from: string;
  samples: number;
  points: Point[];
  conclusions: Conclusion[];
  usage: Conclusion | null;
  outside_limits: number;
  outside_references: number;
  substances: Substance[];
  watched: Watched[];
}

export interface SheetAnswer extends Answer {
  sheet: Sheet | null;
}

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(`the api answered ${status}`);
  }
}

export async function ask<T>(apiUrl: string, path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`${apiUrl}/api/carafe${path}`, { signal });
  if (!response.ok) {
    throw new ApiError(response.status);
  }
  return (await response.json()) as T;
}
