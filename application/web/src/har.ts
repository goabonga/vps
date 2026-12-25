// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * Reads what a program really exchanges in a recording (HAR), in the browser of the visitor.
 *
 * Such a file holds passwords, cookies and customers. Nothing of it is sent: only the names that
 * the description of the API already has come out of here, and the values that it lists itself.
 */

import type { Fields, Operation, Scalar, Use } from "./client";
import { join } from "./fields";

export const MAX_HAR_BYTES = 80 * 1024 * 1024;

interface Entry {
  method: string;
  url: URL;
  status: number;
  query: [string, string][];
  headers: string[];
  sent: unknown;
  received: unknown;
}

export interface Matched {
  operation: Operation;
  entries: Entry[];
}

export class HarError extends Error {}

/** The calls of a recording. */
export function readHar(text: string): Entry[] {
  let entries: unknown;
  try {
    entries = (JSON.parse(text) as { log?: { entries?: unknown } } | null)?.log?.entries;
  } catch {
    throw new HarError("This file is not a HAR recording: it is not JSON.");
  }
  if (!Array.isArray(entries)) {
    throw new HarError("This file is not a HAR recording: it has no calls.");
  }
  return entries.flatMap((one) => {
    const entry = entryOf(one as RawEntry | null);
    return entry ? [entry] : [];
  });
}

interface RawEntry {
  request?: {
    method?: unknown;
    url?: unknown;
    headers?: { name?: unknown }[];
    postData?: { mimeType?: unknown; text?: unknown; params?: unknown };
  };
  response?: { status?: unknown; content?: { text?: unknown; encoding?: unknown } };
}

function entryOf(raw: RawEntry | null): Entry | null {
  const request = raw?.request;
  if (typeof request?.method !== "string" || typeof request.url !== "string") return null;
  let url: URL;
  try {
    url = new URL(request.url);
  } catch {
    return null;
  }
  const content = raw?.response?.content;
  const names = Array.isArray(request.headers) ? request.headers : [];
  return {
    method: request.method.toLowerCase(),
    url,
    status: Number(raw?.response?.status) || 0,
    query: [...url.searchParams],
    headers: names.flatMap((one) =>
      typeof one?.name === "string" ? [one.name.toLowerCase()] : [],
    ),
    sent: bodyOf(request.postData),
    received: jsonOf(content?.text, content?.encoding === "base64"),
  };
}

function jsonOf(text: unknown, encoded = false): unknown {
  if (typeof text !== "string" || !text) return undefined;
  try {
    const plain = encoded
      ? new TextDecoder().decode(Uint8Array.from(atob(text), (one) => one.charCodeAt(0)))
      : text;
    return JSON.parse(plain);
  } catch {
    return undefined;
  }
}

function bodyOf(data: { mimeType?: unknown; text?: unknown; params?: unknown } | undefined) {
  if (!data) return undefined;
  if (Array.isArray(data.params) && data.params.length) {
    const pairs = (data.params as { name?: unknown; value?: unknown }[]).map(
      (one): [string, string] => [String(one?.name ?? ""), String(one?.value ?? "")],
    );
    return nested(pairs);
  }
  if (typeof data.text !== "string") return undefined;
  if (String(data.mimeType).includes("x-www-form-urlencoded")) {
    return nested([...new URLSearchParams(data.text)]);
  }
  return jsonOf(data.text);
}

type Tree = Map<string, Tree | string>;

/** `items[0][price]=x` is an object in a list, in the forms of some APIs. */
function nested(pairs: [string, string][]): Tree {
  const root: Tree = new Map();
  for (const [name, value] of pairs) {
    const parts = name.split(/[[\]]+/).filter((one, index) => one || !index);
    if (name.endsWith("[]")) parts.push("0");
    let node = root;
    for (const part of parts.slice(0, -1)) {
      const next = node.get(part);
      if (next instanceof Map) {
        node = next;
      } else {
        const made: Tree = new Map();
        node.set(part, made);
        node = made;
      }
    }
    node.set(parts.at(-1) ?? "", value);
  }
  return root;
}

/** The operation of each call: by the servers of the description, else by the paths alone. */
export function matchOperations(
  entries: Entry[],
  operations: Operation[],
  servers: string[],
): { matched: Matched[]; others: number } {
  const routes = operations
    .map((operation) => {
      const parts = operation.path.split(/\{[^{}]*\}/).map(escape);
      return { operation, pattern: parts.join("[^/]+"), literal: parts.join("").length };
    })
    .sort((one, other) => other.literal - one.literal);
  const bases = servers.flatMap((server) => {
    try {
      const url = new URL(server.replace(/\{[^{}]*\}/g, "x"), "http://relative.invalid");
      const host = server.includes("{") || url.hostname.endsWith(".invalid") ? "" : url.host;
      return [{ host, path: url.pathname.replace(/\/$/, "") }];
    } catch {
      return [];
    }
  });

  const find = (entry: Entry, prefixes: string[]) =>
    routes.find(
      ({ operation, pattern }) =>
        operation.method === entry.method &&
        prefixes.some((prefix) => new RegExp(`^${prefix}${pattern}/?$`).test(entry.url.pathname)),
    )?.operation;
  const served = (entry: Entry) =>
    bases.filter((one) => one.host === entry.url.host).map((one) => escape(one.path));

  let found = entries.map((entry) => find(entry, served(entry)));
  if (!found.some(Boolean)) {
    // Recorded through a proxy or on a test server: only the end of the path is known.
    found = entries.map((entry) => find(entry, [".*"]));
  }
  const matched = new Map<Operation, Entry[]>();
  found.forEach((operation, index) => {
    const entry = entries[index];
    if (operation && entry) {
      matched.set(operation, [...(matched.get(operation) ?? []), entry]);
    }
  });
  return {
    matched: [...matched].map(([operation, list]) => ({ operation, entries: list })),
    others: found.filter((one) => !one).length,
  };
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** What the calls of one operation use, in the words of the description only. */
export function usageOf({ operation, entries }: Matched, fields: Fields): Use {
  const sends = new Collector(fields.sends);
  const reads = new Collector(fields.reads);
  for (const entry of entries) {
    for (const [name, value] of entry.query) {
      const bare = name.replace(/\[.*$/, "");
      sends.leaf(
        sends.knows(join("query", name)) ? join("query", name) : join("query", bare),
        value,
      );
    }
    for (const name of entry.headers) sends.leaf(join("header", name));
    if (entry.sent !== undefined) sends.visit("body", entry.sent);
    const status = String(entry.status);
    const root = [status, `${status[0]}XX`, "default"].find((one) => reads.knows(one));
    if (root && entry.received !== undefined) reads.visit(root, entry.received);
  }
  return {
    method: operation.method,
    path: operation.path,
    sends: [...sends.found].sort(),
    reads: [...reads.found].sort(),
    values: Object.fromEntries([...sends.values].map(([name, list]) => [name, [...list]])),
  };
}

class Collector {
  readonly found = new Set<string>();
  readonly values = new Map<string, Set<Scalar>>();
  private readonly known: Map<string, Scalar[]>;
  private readonly parents = new Set<string>();

  constructor(fields: Fields["sends"]) {
    this.known = new Map(fields.map((one) => [one.address, one.values ?? []]));
    for (const { address } of fields) {
      const cut = address.lastIndexOf("/");
      // The items of a list of texts are the list itself.
      if (cut > 0 && !address.endsWith("/*")) {
        this.parents.add(address.slice(0, cut).replace(/(\/\*)+$/, ""));
      }
    }
  }

  knows(address: string): boolean {
    return this.known.has(address);
  }

  leaf(address: string, value?: unknown): void {
    if (!this.known.has(address) || !address.includes("/")) return;
    const listed = this.known.get(address) ?? [];
    const same = listed.find((one) => String(one) === String(value));
    // An item is found with its list, which is what the page shows.
    const shown = address.replace(/(\/\*)+$/, "");
    // An empty object says nothing of its fields. A text where an object could be is the field.
    const plain = value !== undefined && value !== null;
    if (shown.includes("/") && (plain || !this.parents.has(shown))) {
      this.found.add(shown);
    }
    if (same !== undefined) {
      this.values.set(address, (this.values.get(address) ?? new Set()).add(same));
    }
  }

  visit(address: string, value: unknown): void {
    if (Array.isArray(value)) {
      value.forEach((one) => this.visit(`${address}/*`, one));
      if (!this.known.has(`${address}/*`) || !value.length) this.leaf(address);
      return;
    }
    const pairs =
      value instanceof Map
        ? ([...value] as [string, unknown][])
        : value && typeof value === "object"
          ? Object.entries(value)
          : null;
    if (!pairs) {
      this.leaf(address, value);
      return;
    }
    let inside = false;
    for (const [name, one] of pairs) {
      const child = join(address, name);
      // The name of a key may be the one of a customer: only its place is told.
      const place = this.known.has(child)
        ? child
        : this.known.has(`${address}/*`)
          ? `${address}/*`
          : "";
      if (place) {
        inside = true;
        this.visit(place, one);
      }
    }
    if (!inside) this.leaf(address);
  }
}

/** Two uses of the same operation, together. */
export function merged(one: Use | undefined, other: Use): Use {
  if (!one) return other;
  const values = { ...one.values };
  for (const [name, list] of Object.entries(other.values)) {
    values[name] = [...new Set([...(values[name] ?? []), ...list])];
  }
  return {
    ...one,
    sends: withoutHeld([...one.sends, ...other.sends]),
    reads: withoutHeld([...one.reads, ...other.reads]),
    values,
  };
}

/** A whole object that was chosen says more than the fields found in it. */
function withoutHeld(addresses: string[]): string[] {
  const all = new Set(addresses);
  return [...all]
    .filter((one) => ![...all].some((other) => one !== other && one.startsWith(`${other}/`)))
    .sort();
}
