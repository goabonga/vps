// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Day } from "./days";

export type Reason = "dirty" | "broken" | "missing";
export type Kind = "promised" | "out" | "late" | Reason;

/** Some of an item that is not on the shelf, and why. */
export interface Taken {
  kind: Kind;
  quantity: number;
  loan_id: string | null;
  borrower: string | null;
  first_day: Day;
  last_day: Day | null;
}

export interface Hold {
  id: string;
  quantity: number;
  reason: Reason;
  since: Day;
  until: Day | null;
  note: string;
}

export interface Item {
  id: string;
  name: string;
  stock: number;
  taken: Taken[];
  holds: Hold[];
  crates: { id: string; label: string }[];
}

/** A line of a count: of a departure (asked, went) or of a return. */
export interface CountLine {
  item: string;
  asked?: number;
  went?: number;
  good?: number;
  dirty?: number;
  broken?: number;
  missing?: number;
  still_out?: number;
}

export interface Handover {
  id: string;
  kind: "departure" | "return";
  lines: CountLine[];
  note: string;
  done_at: string;
  open: boolean;
  signed_at: string | null;
  signer: string;
  signed_on: string;
  remark: string;
}

export type LoanState = "promised" | "out" | "late" | "expired" | "closed" | "cancelled";

export interface Loan {
  id: string;
  borrower: string;
  contact: string;
  phone: string;
  first_day: Day;
  last_day: Day;
  state: LoanState;
  lines: { item_id: string; asked: number; held: number; went: number | null }[];
  handovers: Handover[];
}

export interface Shed {
  name: string;
  example: boolean;
  today: Day;
  deleted_on: Day;
  items: Item[];
  loans: Loan[];
  shortages: { item_id: string; first_day: Day; count: number; loans: string[] }[];
}

export interface Availability {
  first_day: Day;
  last_day: Day;
  items: { item_id: string; stock: number; free: number; days: number[]; why: Taken[] }[];
}

export interface Label {
  id: string;
  label: string;
  item: string;
  tag: string;
}

export interface Crate {
  shed: string;
  item: string;
  label: string;
  waiting: {
    id: string;
    kind: "departure" | "return";
    borrower: string;
    last_day: Day;
    lines: CountLine[];
    note: string;
  }[];
}

export interface Short {
  item_id: string;
  free: number;
  wanted: number;
}

/** What the api refuses, by its code, or "offline" when it does not answer. */
export class Refusal extends Error {
  readonly code: string;
  readonly items: Short[];

  constructor(code: string, items: Short[] = []) {
    super(code);
    this.code = code;
    this.items = items;
  }
}

export type Call = <T = void>(method: string, path: string, body?: unknown) => Promise<T>;

/** Calls the api with the secret of a link, or without any. */
export function caller(apiUrl: string, secret = ""): Call {
  return async <T>(method: string, path: string, body?: unknown): Promise<T> => {
    let response: Response;
    try {
      response = await fetch(`${apiUrl}/api/remise${path}`, {
        method,
        headers: {
          ...(secret ? { Authorization: `Bearer ${secret}` } : {}),
          ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(15_000),
      });
    } catch {
      throw new Refusal("offline");
    }
    if (response.ok) {
      return (response.status === 204 ? undefined : await response.json()) as T;
    }
    const answer = (await response.json().catch(() => ({}))) as {
      detail?: { code?: string; items?: Short[] };
    };
    const code = response.status === 422 && !answer.detail?.code ? "invalid" : answer.detail?.code;
    throw new Refusal(code ?? "unavailable", answer.detail?.items);
  };
}

/** The page chooses the ids: what is sent again after a lost answer is not counted twice. */
export function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}
