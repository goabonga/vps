// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the page shows of the api. */
export interface ApiState {
  healthy: boolean;
  version: string;
}

export interface DocTitle {
  slug: string;
  title: string;
}

export interface Version {
  number: string;
  published_at: string;
  changelog: string;
  size: number;
  sha256: string;
  signature: string;
  file_name: string;
  files: string[];
  docs: DocTitle[];
}

export interface Solution {
  slug: string;
  title: string;
  summary: string;
  free: boolean;
  license: string;
  contents: string[];
  requirements: string[];
  /** From the last one to the first one. */
  versions: Version[];
}

export type Period = "month" | "year";

export interface Offer {
  /** In cents. */
  month: number;
  year: number;
  currency: string;
  /** What to say beside the prices, such as "an example". */
  note: string;
  terms_version: string;
  grace_days: number;
}

export interface Catalogue {
  offer: Offer;
  open: { accounts: boolean; payment: boolean };
  signers: string[];
  solutions: Solution[];
}

export interface Doc {
  title: string;
  text: string;
}

export interface Subscription {
  state: "none" | "active" | "ending" | "unpaid" | "blocked" | "withdrawn" | "ended";
  opens: boolean;
  until: string | null;
  period: Period | null;
  started_at: string | null;
  order: string | null;
  may_withdraw: boolean;
  must_ask_delivery: boolean;
}

export interface Delivered {
  slug: string;
  number: string;
  at: string;
  via: "page" | "token";
}

export interface Token {
  id: string;
  name: string;
  created_at: string;
  expires_at: string;
  used_on: string | null;
}

export interface Account {
  email: string;
  subscription: Subscription;
  downloads: Delivered[];
  tokens: Token[];
}

/** An error of the api: `code` says which one, for the page to explain it. */
export class ApiError extends Error {
  readonly code: string;

  constructor(code: string) {
    super(code);
    this.code = code;
  }
}

const MESSAGES: Record<string, string> = {
  away: "The service does not answer. Check your connection, then try again.",
  address: "This download address was already used, or has expired. Start the download again.",
  busy: "Too many people are signing in. Try again in an hour.",
  changed: "The price or the terms have just changed. Reload the page to read them again.",
  closed: "This service is not open yet.",
  delivery: "Ask for the delivery of your solutions first.",
  email: "This is not the address of this account.",
  invalid: "The service did not understand the request. Check what you wrote.",
  link: "This link was already used, or has expired. Ask for a new one.",
  "no-access": "A running subscription is needed.",
  "no-file": "This file is not available for now. Try again later.",
  "no-subscription": "There is no running subscription on this account.",
  "no-withdrawal":
    "It is too late to withdraw: the time has passed, or the delivery was asked for.",
  "signed-out": "Sign in first.",
  stripe: "The payment service does not answer. Try again in a few minutes.",
  subscribed: "You already have a subscription.",
  "too-many": "Too many requests. Try again in a few minutes.",
  tokens: "You already have ten tokens. Revoke one first.",
  "unknown-page": "This page of documentation does not exist.",
  "unknown-version": "This version does not exist.",
};

export function explain(error: unknown): string {
  const code = error instanceof ApiError ? error.code : "away";
  return MESSAGES[code] ?? "Something went wrong in the service. Try again later.";
}

export function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : "away";
}

export class Api {
  readonly url: string;

  constructor(url: string) {
    this.url = url;
  }

  /** Calls a route of the shop with the session of the visitor. */
  async call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    // The api only accepts a change that carries this header: a form of another site cannot.
    const headers: Record<string, string> = { "X-Chevetre": "1" };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    const response = await fetch(`${this.url}/api/chevetre${path}`, {
      method,
      // GET is a simple request: without the header, the browser asks nothing first.
      headers: method === "GET" ? {} : headers,
      credentials: "include",
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
    const answer = (await response.json().catch(() => ({}))) as { detail?: { code?: string } };
    if (!response.ok) {
      const invalid = response.status === 422 ? "invalid" : "error";
      throw new ApiError(answer.detail?.code ?? invalid);
    }
    return answer as T;
  }

  get<T>(path: string, signal?: AbortSignal): Promise<T> {
    return this.call<T>("GET", path, undefined, signal);
  }

  post<T>(path: string, body?: unknown): Promise<T> {
    return this.call<T>("POST", path, body);
  }

  delete<T>(path: string, body?: unknown): Promise<T> {
    return this.call<T>("DELETE", path, body);
  }

  sampleUrl(slug: string, number: string): string {
    return `${this.url}/api/chevetre/samples/${slug}/${number}`;
  }
}

async function get(url: string, signal: AbortSignal): Promise<Record<string, string>> {
  const response = await fetch(url, { signal });
  if (!response.ok) {
    throw new Error(`GET ${url} answered ${response.status}`);
  }
  return (await response.json()) as Record<string, string>;
}

/** Asks the api for its health and its version; fails when it does not answer. */
export async function fetchApiState(apiUrl: string, signal: AbortSignal): Promise<ApiState> {
  const [health, version] = await Promise.all([
    get(`${apiUrl}/api/health`, signal),
    get(`${apiUrl}/api/version`, signal),
  ]);
  return { healthy: health.status === "ok", version: version.version ?? "" };
}
