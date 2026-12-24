// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api of reprise answers. */

export type State = "open" | "returned" | "claimed" | "doubt" | "fixed" | "dismissed";
export type Impact = "minor" | "moderate" | "serious" | "critical";
export type Proof = "human" | "passed" | "absent" | "gone";
export type NoteKind =
  "comment" | "claimed" | "verified" | "still" | "confirmed" | "dismissed" | "reopened";

export interface Report {
  number: number;
  taken_at: string;
  tools: string[];
  pages: number;
  occurrences: number;
  criteria: string[];
}

export interface Fault {
  number: number;
  rule: string | null;
  title: string;
  impact: Impact | null;
  wcag: string[];
  rgaa: string[];
  who: string;
  component: string;
  state: State;
  proof: Proof | null;
  /** One letter for each report, see thread.ts. */
  thread: string;
  occurrences: number;
  open_pages: number;
  closed_pages: number;
  returns: number;
  contradicted: boolean;
  last_seen: number | null;
  fixed_at: string | null;
  since: "first" | "rule" | "page" | "new" | "person";
  looks: number;
  maybe: { number: number; score: number; reasons: string[] } | null;
  asked_by: number[];
  reason: string;
}

export interface FaultDetail extends Fault {
  pages: {
    path: string;
    count: number;
    proof: Proof | null;
    report?: number;
    selector?: string;
    snippet?: string;
  }[];
  marks: {
    id: number;
    report: number;
    how: "new" | "alike" | "person";
    score: number;
    reasons: string[];
    component: string;
  }[];
  notes: { at: string; kind: NoteKind; author: string; text: string }[];
}

export type Role = "owner" | "reader" | "sender";

export interface Site {
  name: string;
  example: boolean;
  role: Role;
  keys: Role[];
  expires_at: string;
  reports: Report[];
  pages: { path: string; last: number }[];
  faults: Fault[];
}

/** What a report changed: the numbers of the faults. */
export interface Told {
  number: number;
  components: number;
  new: number[];
  asked: number[];
  returned: number[];
  fixed: number[];
  alike: number[];
}

const MESSAGES: Record<string, string> = {
  unknown_link:
    "This link opens nothing: it is incomplete, it was replaced, or the site has expired.",
  not_allowed: "This link does not allow that.",
  too_many_requests: "Too many requests in a short time. Try again in a few minutes.",
  too_large: "This is too large: 4 MB at most each time.",
  busy: "Several reports are arriving at once. Try again in a moment.",
  too_slow: "Sending took too long. Try again.",
  unavailable: "The service does not answer. Try again in a moment.",
  not_json: "This file is not JSON.",
  unknown_format: "This file is not a report of axe-core, Lighthouse or pa11y.",
  no_accessibility: "This Lighthouse report has no accessibility part.",
  page_missing: "This report does not say which page it is about: give its path.",
  no_page: "No page was looked at in this report.",
  in_the_future: "The date of this report is in the future.",
  too_many_pages: "This report has more than 200 pages. Send it in several parts.",
  too_many_nodes: "This report has more than 20,000 elements. Send it in several parts.",
  too_many_groups: "This report has more than 1,000 different faults.",
  already_sent: "This report was already sent.",
  too_old: "The site already has a more recent report than this one.",
  too_many_reports: "This site already has 100 reports, the maximum.",
  too_many_faults: "This site already has 2,000 faults, the maximum.",
  too_large_site: "This site has too many pages and faults to follow.",
  too_many_notes: "This fault already has 200 notes, the maximum.",
  no_fault: "No fault has this number.",
  other_rule: "These two faults do not come from the same rule.",
};

export class ApiError extends Error {
  constructor(readonly code: string) {
    super(MESSAGES[code] ?? "Something went wrong. Try again.");
  }
}

export interface Client {
  get<T>(path: string, signal?: AbortSignal): Promise<T>;
  send<T>(method: "POST" | "DELETE", path: string, body?: unknown): Promise<T>;
}

/** Calls the api with the secret of a link, which only travels in a header. */
export function createClient(apiUrl: string, secret: string): Client {
  async function call<T>(method: string, path: string, options: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${apiUrl}/api/reprise${path}`, {
        method,
        headers: {
          ...(secret ? { Authorization: `Bearer ${secret}` } : {}),
          ...(options.body ? { "Content-Type": "application/json" } : {}),
        },
        ...options,
      });
    } catch (error) {
      if (options.signal?.aborted) {
        throw error;
      }
      throw new ApiError("unavailable");
    }
    if (!response.ok) {
      const answer = (await response.json().catch(() => ({}))) as { detail?: { code?: string } };
      throw new ApiError(answer.detail?.code ?? `status ${response.status}`);
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }
  return {
    get: (path, signal) => call("GET", path, { signal }),
    send: (method, path, body) =>
      call(method, path, {
        body:
          body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
      }),
  };
}

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
