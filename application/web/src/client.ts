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

/** Reads a file, which the api does not keep. */
export async function checkFile(apiUrl: string, file: Blob): Promise<Report> {
  const headers = { "Content-Type": "application/octet-stream" };
  const response = await call(`${apiUrl}/api/recto/check`, { method: "POST", body: file, headers });
  return (await response.json()) as Report;
}

export async function fetchExample(apiUrl: string, name: string): Promise<Blob> {
  return (await call(`${apiUrl}/api/recto/examples/${name}`)).blob();
}
