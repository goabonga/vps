// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Known, Plan, Service, Stack } from "./types";

/** What the page shows of the api. */
export interface ApiState {
  healthy: boolean;
  version: string;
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

export type Refusal = "away" | "gone" | "too-often" | "refused" | "full";

export class ApiError extends Error {
  constructor(readonly refusal: Refusal) {
    super(refusal);
  }
}

const REFUSALS: Record<number, Refusal> = { 404: "gone", 429: "too-often", 503: "full" };

/** The upgrade routes. A secret only goes in a header: an address is written in logs. */
export class Escales {
  constructor(private readonly apiUrl: string) {}

  private async call<T>(
    method: string,
    path: string,
    { body, secret, signal }: { body?: unknown; secret?: string; signal?: AbortSignal } = {},
  ): Promise<T> {
    const headers: Record<string, string> = {};
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (secret !== undefined) {
      headers.Authorization = `Bearer ${secret}`;
    }
    let response: Response;
    try {
      response = await fetch(`${this.apiUrl}/api/escales${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
      });
    } catch (error) {
      if (signal?.aborted) {
        throw error;
      }
      throw new ApiError("away");
    }
    if (!response.ok) {
      const other = response.status >= 500 ? "away" : "refused";
      throw new ApiError(REFUSALS[response.status] ?? other);
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  catalogue(signal?: AbortSignal): Promise<Known[]> {
    return this.call("GET", "/catalogue", { signal });
  }

  plan(services: Service[], signal?: AbortSignal): Promise<Plan> {
    return this.call("POST", "/plan", { body: { services }, signal });
  }

  save(services: Service[], done: string[]): Promise<{ secret: string; kept_until: string }> {
    return this.call("POST", "/stacks", { body: { services, done } });
  }

  open(secret: string, signal?: AbortSignal): Promise<Stack> {
    return this.call("GET", "/stack", { secret, signal });
  }

  replace(secret: string, services: Service[], done: string[]): Promise<Stack> {
    return this.call("PUT", "/stack", { secret, body: { services, done } });
  }

  remove(secret: string): Promise<void> {
    return this.call("DELETE", "/stack", { secret });
  }
}
