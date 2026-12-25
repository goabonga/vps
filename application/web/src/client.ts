// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** A field of the XML: its term in the European standard, its value and its place. */
export interface Spot {
  term: string;
  name: string;
  of: string;
  value: string;
  path: string;
  line: number;
}

export interface Fault {
  code: string;
  level: "error" | "warning";
  title: string;
  what: string;
  fix: string;
  /** French words to write as they are, or nothing. */
  quote: string;
  spots: Spot[];
}

/** A value on the page. The box is in parts of the page. */
export interface Seen {
  page: number;
  text: string;
  box: { left: number; top: number; width: number; height: number };
}

export interface Match {
  term: string;
  name: string;
  state: "same" | "different" | "unclear" | "missing";
  verso: string;
  seen: Seen[];
}

export interface Report {
  kind: "factur-x" | "cii" | "ubl";
  syntax: string;
  level: string;
  page_count: number;
  has_text: boolean;
  pages: { ratio: number; image: string }[];
  faults: Fault[];
  errors: number;
  warnings: number;
  matches: Match[];
  verso: { title: string; fields: Spot[] }[];
  line_count: number;
  checks: { code: string; title: string; state: "passed" | "fault" | "skipped" }[];
}

export interface Check {
  id: string;
  at: string;
  version: string;
  kind: string;
  errors: string[];
  warnings: string[];
}

export interface Log {
  name: string;
  deleted_on: string;
  titles: Record<string, string>;
  checks: Check[];
}

/** Why the api refused, by its code. */
export class Problem extends Error {
  readonly code: string;
  readonly line: number;

  constructor(code: string, line = 0) {
    super(code);
    this.code = code;
    this.line = line;
  }
}

async function call(url: string, options: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Problem("away");
  }
  if (response.ok) {
    return response;
  }
  const body = (await response.json().catch(() => null)) as {
    detail?: { code?: string; line?: number };
  } | null;
  throw new Problem(body?.detail?.code ?? "unknown", body?.detail?.line);
}

const bearer = (key: string) => ({ Authorization: `Bearer ${key}` });

/** Reads a file. With a logbook, the codes of its faults are kept there. */
export async function checkFile(
  apiUrl: string,
  file: Blob,
  log?: { key: string; version: string },
): Promise<Report> {
  const url = log
    ? `${apiUrl}/api/recto/log/checks?version=${encodeURIComponent(log.version)}`
    : `${apiUrl}/api/recto/check`;
  const headers = {
    "Content-Type": "application/octet-stream",
    ...(log ? bearer(log.key) : {}),
  };
  const response = await call(url, { method: "POST", body: file, headers });
  return (await response.json()) as Report;
}

export async function fetchExample(apiUrl: string, name: string): Promise<Blob> {
  return (await call(`${apiUrl}/api/recto/examples/${name}`)).blob();
}

export async function createLog(apiUrl: string, name: string): Promise<string> {
  const response = await call(`${apiUrl}/api/recto/logs`, {
    method: "POST",
    body: JSON.stringify({ name }),
    headers: { "Content-Type": "application/json" },
  });
  return ((await response.json()) as { key: string }).key;
}

export async function fetchLog(apiUrl: string, key: string): Promise<Log> {
  const response = await call(`${apiUrl}/api/recto/log`, { headers: bearer(key) });
  return (await response.json()) as Log;
}

export async function deleteLog(apiUrl: string, key: string): Promise<void> {
  await call(`${apiUrl}/api/recto/log`, { method: "DELETE", headers: bearer(key) });
}
