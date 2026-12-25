// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api of sillage answers. The secret of the link is only in a header. */

export type Level = "critical" | "high" | "medium" | "low" | "none" | "unknown";
export type Status = "undecided" | "investigating" | "affected" | "not_affected" | "fixed";
export type Counts = Partial<Record<Level, number>>;

export interface Product {
  id: string;
  name: string;
  demo: boolean;
  private_prefixes: string[];
}

export interface Month {
  month: string;
  severity: Level;
  count: number;
  open: number;
}

export interface VersionSummary {
  id: string;
  name: string;
  shipped_on: string;
  supported_until: string | null;
  customers: number | null;
  components: number;
  skipped: number;
  waiting: boolean;
  asked: boolean;
  checked_at: string | null;
  found: number;
  open: Counts;
  known_at_shipping: number;
  months: Month[];
}

export interface Space {
  name: string;
  deleted_on: string;
  osv: { answered_at: string | null; outage_at: string | null };
  products: (Product & { versions: VersionSummary[] })[];
}

export interface Decision {
  status: Exclude<Status, "undecided">;
  justification: string;
  detail: string;
  fixed_in: string;
  author: string;
  at: string;
}

export interface Part {
  ecosystem: string;
  package: string;
  version: string;
  fixed: string[];
}

export interface Finding {
  key: string;
  names: string[];
  summary: string;
  severity: {
    level: Level;
    origin: "malicious" | "source" | "cvss" | "";
    source: string;
    score: number | null;
    vector: string;
  };
  sources: { id: string; name: string; licence: string }[];
  published: string | null;
  found_at: string;
  components: Part[];
  status: Status;
  open: boolean;
  history: Decision[];
}

export interface Skipped {
  name: string;
  version: string;
  reason: "no_purl" | "no_version" | "not_covered" | "private" | "refused";
}

export interface Version extends VersionSummary {
  product: Product;
  format: string;
  digest: string;
  uploaded_at: string;
  skipped_list: Skipped[];
  findings: (Finding & { later: boolean })[];
}

export interface Change extends Finding {
  kind: "new" | "severity" | "withdrawn";
  at: string;
  product: Product;
  previous: Level | null;
  versions: { id: string; name: string; customers: number | null; status: Status }[];
}

export interface Token {
  id: string;
  name: string;
  created_at: string;
  used_at: string | null;
}

export interface NewDecision {
  versions: string[];
  vulnerabilities: string[];
  status: Exclude<Status, "undecided">;
  justification: string;
  detail: string;
  fixed_in: string;
  author: string;
}

export interface Shipment {
  shipped_on: string;
  supported_until: string;
  customers: string;
}

/** An error whose code the interface translates. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}

async function codeOf(response: Response): Promise<string> {
  try {
    const { detail } = (await response.json()) as { detail?: { code?: string } | unknown[] };
    if (detail && !Array.isArray(detail) && detail.code) {
      return detail.code;
    }
  } catch {
    // An answer that does not come from the api.
  }
  return response.status === 422 ? "invalid" : "unavailable";
}

export class Client {
  constructor(
    private readonly apiUrl: string,
    readonly key: string = "",
  ) {}

  private async send(method: string, path: string, body?: BodyInit): Promise<Response> {
    const headers: Record<string, string> = {};
    if (this.key) {
      headers.Authorization = `Bearer ${this.key}`;
    }
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    let response: Response;
    try {
      response = await fetch(`${this.apiUrl}/api/sillage${path}`, {
        method,
        headers,
        body,
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
    } catch {
      throw new ApiError("unreachable", 0);
    }
    if (!response.ok) {
      throw new ApiError(await codeOf(response), response.status);
    }
    return response;
  }

  private async ask<T>(method: string, path: string, body?: unknown): Promise<T> {
    const response = await this.send(
      method,
      path,
      body === undefined ? undefined : JSON.stringify(body),
    );
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }

  createSpace(name: string) {
    return this.ask<{ key: string }>("POST", "/spaces", { name });
  }
  space() {
    return this.ask<Space>("GET", "/space");
  }
  deleteSpace() {
    return this.ask<void>("DELETE", "/space");
  }
  renewKey() {
    return this.ask<{ key: string }>("POST", "/space/key");
  }
  addExample() {
    return this.ask<Product>("POST", "/demo");
  }
  createProduct(name: string, prefixes: string[]) {
    return this.ask<Product>("POST", "/products", { name, private_prefixes: prefixes });
  }
  changeProduct(id: string, name: string, prefixes: string[]) {
    return this.ask<Product>("PUT", `/products/${id}`, { name, private_prefixes: prefixes });
  }
  deleteProduct(id: string) {
    return this.ask<void>("DELETE", `/products/${id}`);
  }
  check(product: string) {
    return this.ask<void>("POST", `/products/${product}/check`);
  }
  tokens(product: string) {
    return this.ask<Token[]>("GET", `/products/${product}/tokens`);
  }
  createToken(product: string, name: string) {
    return this.ask<{ token: string }>("POST", `/products/${product}/tokens`, { name });
  }
  deleteToken(product: string, id: string) {
    return this.ask<void>("DELETE", `/products/${product}/tokens/${id}`);
  }
  async upload(product: string, name: string, file: Blob, shipment: Shipment) {
    const query = new URLSearchParams(
      Object.entries(shipment).filter(([, value]) => value !== ""),
    ).toString();
    const path = `/products/${product}/versions/${encodeURIComponent(name)}`;
    const response = await this.send("PUT", `${path}${query && `?${query}`}`, file);
    return (await response.json()) as { id: string; components: number; skipped: number };
  }
  async version(id: string): Promise<Version> {
    // The number of the summary and the list have the same name in the api.
    const answer = await this.ask<
      Omit<Version, "skipped" | "skipped_list"> & { skipped: Skipped[] }
    >("GET", `/versions/${id}`);
    return { ...answer, skipped: answer.skipped.length, skipped_list: answer.skipped };
  }
  deleteVersion(id: string) {
    return this.ask<void>("DELETE", `/versions/${id}`);
  }
  changes(days: number) {
    return this.ask<Change[]>("GET", `/changes?days=${days}`);
  }
  decide(decision: NewDecision) {
    return this.ask<{ decisions: number }>("POST", "/decisions", decision);
  }
  async vex(id: string): Promise<Blob> {
    return (await this.send("GET", `/versions/${id}/vex`)).blob();
  }
}
