// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the page shows of the api. */
export interface ApiState {
  healthy: boolean;
  version: string;
}

async function get(url: string): Promise<Record<string, string>> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`GET ${url} answered ${response.status}`);
  }
  return (await response.json()) as Record<string, string>;
}

/** Asks the api for its health and its version; fails when it does not answer. */
export async function fetchApiState(apiUrl: string): Promise<ApiState> {
  const [health, version] = await Promise.all([
    get(`${apiUrl}/api/health`),
    get(`${apiUrl}/api/version`),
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
export async function fetchPerson(): Promise<Person | null> {
  const response = await fetch("/api/me", { headers: FROM_PAGE });
  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`GET /api/me answered ${response.status}`);
  }
  return (await response.json()) as Person;
}

/** Ends the session of this site, and gives the address where the one of the accounts ends, or
 * nothing when they have none. */
export async function signOut(): Promise<string> {
  const response = await fetch("/sign-out", { method: "POST", headers: FROM_PAGE });
  if (!response.ok) {
    throw new Error(`POST /sign-out answered ${response.status}`);
  }
  return ((await response.json()) as { next: string }).next;
}

/** What the server says of what somebody typed. */
export interface Answer {
  result: string;
  /** What may prove it is them, after the password. */
  factors?: string[];
  /** Whose account the link of an email opens. */
  email?: string;
  /** Why a password is refused. */
  reason?: string;
}

/** Brings what somebody typed to our server; fails when no answer of its own comes back. */
export async function send(path: string, values: Record<string, string>): Promise<Answer> {
  const response = await fetch(path, {
    method: "POST",
    headers: { ...FROM_PAGE, "Content-Type": "application/json" },
    body: JSON.stringify(values),
  });
  const answer = (await response.json()) as Partial<Answer>;
  if (typeof answer.result !== "string") {
    throw new Error(`POST ${path} answered ${response.status}`);
  }
  return answer as Answer;
}
