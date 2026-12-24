// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api answers, and how to ask it. */

export type Verdict = "breaks" | "check" | "quiet" | "same";

export interface ReportLine {
  id: number;
  verdict: Verdict;
  breaks: number;
  checks: number;
  old_version: string;
  new_version: string;
  created_at: string;
}

export interface Place {
  operation: string;
  field: string;
  touches: string[];
}

export interface Item {
  code: string;
  direction: "" | "sent" | "read";
  sentence: string;
  advice: string;
  reason: string;
  before: string;
  after: string;
  where: Place[];
  places: number;
}

export type Others = Record<"added" | "removed" | "changed", string[]>;

/** The name of an operation, what happened to it, and "used" when the team uses it. */
export type Thread = [name: string, state: string, used: string];

export interface Content {
  verdict: Verdict;
  old: { title: string; version: string };
  new: { title: string; version: string };
  counts: Record<"breaks" | "check" | "ignored" | "added" | "removed" | "changed" | "uses", number>;
  partial: boolean;
  breaks: Item[];
  check: Item[];
  ignored: Item[];
  others: Others;
  reasons: Record<string, number>;
  threads: Thread[];
}

export type Report = ReportLine & { content: Content };

export interface Description {
  title: string;
  version: string;
  operations: number;
  received_at: string;
}

export type Scalar = string | number | boolean;

export interface Use {
  method: string;
  path: string;
  sends: string[];
  reads: string[];
  values: Record<string, Scalar[]>;
}

export interface Api {
  id: string;
  name: string;
  reference: Description | null;
  candidate: Description | null;
  uses: Use[];
  reports: ReportLine[];
  has_token: boolean;
}

export interface Space {
  name: string;
  demo: boolean;
  expires_at: string;
  apis: {
    id: string;
    name: string;
    reference: Description | null;
    uses: number;
    last: ReportLine | null;
  }[];
}

export interface Operation {
  method: string;
  path: string;
  summary: string;
  deprecated: boolean;
}

export interface Field {
  address: string;
  type: string;
  required: boolean;
  values?: Scalar[];
}

export interface Fields {
  sends: Field[];
  reads: Field[];
  partial: boolean;
}

/** The api said no, with a sentence for the visitor. */
export class Refused extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const AWAY = "The service does not answer. Check your connection, then try again.";

export class Client {
  constructor(
    private readonly apiUrl: string,
    private readonly link: string = "",
  ) {}

  async call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    const headers: Record<string, string> = {};
    if (this.link) headers.Authorization = `Bearer ${this.link}`;
    // A file goes as it is, the rest in JSON.
    const isFile = body instanceof Blob;
    if (body !== undefined && !isFile) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`${this.apiUrl}/api/accroc/${path}`, {
        method,
        headers,
        body: body === undefined ? null : isFile ? body : JSON.stringify(body),
        signal: signal ?? null,
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new Refused(0, AWAY);
    }
    if (response.status === 204) return undefined as T;
    const answer: unknown = await response.json().catch(() => null);
    if (!response.ok) throw new Refused(response.status, reasonOf(response.status, answer));
    return answer as T;
  }

  demo = () => this.call<{ key: string; api: string }>("POST", "demo");
  createSpace = (name: string) => this.call<{ key: string }>("POST", "spaces", { name });
  space = (signal?: AbortSignal) => this.call<Space>("GET", "space", undefined, signal);
  deleteSpace = () => this.call<void>("DELETE", "space");
  createApi = (name: string) => this.call<Api>("POST", "apis", { name });
  api = (id: string, signal?: AbortSignal) =>
    this.call<Api>("GET", `apis/${id}`, undefined, signal);
  deleteApi = (id: string) => this.call<void>("DELETE", `apis/${id}`);
  putReference = (id: string, file: Blob) =>
    this.call<{ api: Api; lost: string[] }>("PUT", `apis/${id}/reference`, file);
  check = (id: string, file: Blob) => this.call<Report>("POST", `apis/${id}/checks`, file);
  adopt = (id: string) => this.call<{ api: Api; lost: string[] }>("POST", `apis/${id}/adopt`);
  report = (id: string, number: number, signal?: AbortSignal) =>
    this.call<Report>("GET", `apis/${id}/reports/${number}`, undefined, signal);
  operations = (id: string, signal?: AbortSignal) =>
    this.call<{ servers: string[]; operations: Operation[] }>(
      "GET",
      `apis/${id}/operations`,
      undefined,
      signal,
    );
  fields = (id: string, method: string, path: string, signal?: AbortSignal) =>
    this.call<Fields>(
      "GET",
      `apis/${id}/fields?${new URLSearchParams({ method, path })}`,
      undefined,
      signal,
    );
  putUses = (id: string, uses: Use[]) => this.call<Api>("PUT", `apis/${id}/uses`, { uses });
  createToken = (id: string) => this.call<{ token: string }>("POST", `apis/${id}/token`);
  deleteToken = (id: string) => this.call<void>("DELETE", `apis/${id}/token`);
}

function reasonOf(status: number, answer: unknown): string {
  const detail = (answer as { detail?: { message?: unknown } } | null)?.detail;
  if (typeof detail?.message === "string") return detail.message;
  if (status === 413) return "The file is too large: 10 MB at most.";
  if (status === 422) return "This text is not accepted.";
  return status >= 500 ? "The service had a problem. Try again." : AWAY;
}
