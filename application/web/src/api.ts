// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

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

/** Who signed in. */
export interface Person {
  id: string;
  roles: string[];
}

// A form of another site cannot send it: the server refuses a call without it.
const FROM_PAGE = { "X-Vps-Page": "1" };

/** Asks who signed in: null when nobody did, a failure when nothing can tell. */
export async function fetchPerson(signal: AbortSignal): Promise<Person | null> {
  const response = await fetch("/api/me", { signal, headers: FROM_PAGE });
  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`GET /api/me answered ${response.status}`);
  }
  return (await response.json()) as Person;
}

/** Ends the session of this site, and gives the address where the one of the accounts ends. */
export async function signOut(): Promise<string> {
  const response = await fetch("/sign-out", { method: "POST", headers: FROM_PAGE });
  if (!response.ok) {
    throw new Error(`POST /sign-out answered ${response.status}`);
  }
  return ((await response.json()) as { next: string }).next;
}
