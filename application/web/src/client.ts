// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api of the log answers. The secret of the link only travels in a header. */

export const PARTS = [
  "roof",
  "facade",
  "stairs",
  "lift",
  "electricity",
  "pipes",
  "doors",
  "heating",
  "outside",
  "cellar",
  "structure",
  "building",
] as const;
export type Part = (typeof PARTS)[number];
export type Guarantee = "completion" | "equipment" | "ten_year";

export interface Building {
  name: string;
  example: boolean;
  editor: boolean;
  expires_on: string;
}

export interface Lot {
  id: number;
  name: string;
}

export interface Key {
  id: number;
  name: string;
  total: number;
  shares: number[];
  sum: number;
}

export interface Shares {
  lots: Lot[];
  keys: Key[];
}

export interface NewShares {
  lots: { id: number | null; name: string }[];
  keys: { id: number | null; name: string; total: number; shares: number[] }[];
}

interface Line {
  part: Part;
  title: string;
  company: string;
  paper: string;
  note: string;
}

export interface Work extends Line {
  kind: "work";
  received_on: string;
  guarantees: Guarantee[];
  damage_insurance: string;
}

export interface Contract extends Line {
  kind: "contract";
  reference: string;
  starts_on: string;
  ends_on: string | null;
  renewal: number;
  notice: number;
}

export interface Check extends Line {
  kind: "check";
  every: number;
  done_on: string[];
}

export interface Event extends Line {
  kind: "event";
  happened_on: string;
}

export type NewEntry = Work | Contract | Check | Event;

export interface Held {
  guarantee: Guarantee;
  until: string;
  runs: boolean;
}

/** An entry with the dates that the api computed. */
export type Entry = { id: string } & (
  | (Work & { guarantees_until: Held[] })
  | (Contract & { term: { ends_on: string | null; leave_by: string | null; runs: boolean } })
  | (Check & { next_on: string | null })
  | Event
);

export interface Due {
  entry: string;
  what: Guarantee | "leave_by" | "renews" | "contract_end" | "check";
  on: string | null;
  days: number | null;
}

export interface Log {
  today: string;
  entries: Entry[];
  due: Due[];
}

interface Found {
  entry: string;
  title: string;
  company: string;
  paper: string;
}

export interface Coverage {
  works: (Found & { guarantees: Held[]; damage_insurance: string })[];
  contracts: (Found & { reference: string })[];
}

export interface ExpenseDetails {
  spent_on: string;
  label: string;
  company: string;
  paper: string;
  part: Part;
  cents: number;
}

export interface Expense extends ExpenseDetails {
  id: string;
  key_name: string;
}

export interface SharedPart {
  lot: number;
  name: string;
  share: number;
  cents: number;
  remainder: number;
  extra: boolean;
}

export interface Explained extends ExpenseDetails {
  key_name: string;
  total: number;
  left: number;
  parts: SharedPart[];
}

export interface Year {
  year: number;
  cents: number;
  lots: { id: number; name: string; cents: number }[];
  expenses: (Expense & { parts: Record<string, number> })[];
}

export interface Handover {
  format: "main-courante";
  version: 1;
  exported_on: string;
  name: string;
  shares: { lots: Lot[]; keys: Omit<Key, "sum">[] };
  entries: NewEntry[];
  expenses: (ExpenseDetails & {
    key_name: string;
    parts: Omit<SharedPart, "remainder" | "extra">[];
  })[];
}

/** An error whose code the page translates. */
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
    private readonly secret = "",
  ) {}

  private async call<T>(method: string, path: string, body?: string): Promise<T> {
    const headers: Record<string, string> = {};
    if (this.secret) {
      headers.Authorization = `Bearer ${this.secret}`;
    }
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    const response = await fetch(`${this.apiUrl}/api/building-log${path}`, {
      method,
      headers,
      body,
    });
    if (!response.ok) {
      throw new ApiError(await codeOf(response), response.status);
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  private get<T>(path: string): Promise<T> {
    return this.call("GET", path);
  }

  private send<T>(method: string, path: string, body?: unknown): Promise<T> {
    return this.call(method, path, body === undefined ? undefined : JSON.stringify(body));
  }

  private async secretOf(path: string, body?: string): Promise<string> {
    return (await this.call<{ secret: string }>("POST", path, body)).secret;
  }

  create = (name: string) => this.secretOf("/buildings", JSON.stringify({ name }));
  example = () => this.secretOf("/example");
  /** json: the text that a handover file holds. */
  takeOver = (json: string) => this.secretOf("/buildings/handover", json);

  building = () => this.get<Building>("/building");
  rename = (name: string) => this.send<void>("PUT", "/building", { name });
  delete = () => this.send<void>("DELETE", "/building");
  renewLink = () => this.secretOf("/building/link");
  renewReader = () => this.secretOf("/building/reader");
  closeReader = () => this.send<void>("DELETE", "/building/reader");

  shares = () => this.get<Shares>("/shares");
  writeShares = (shares: NewShares) => this.send<void>("PUT", "/shares", shares);

  log = () => this.get<Log>("/entries");
  addEntry = (entry: NewEntry) => this.send<{ id: string }>("POST", "/entries", entry);
  changeEntry = (id: string, entry: NewEntry) => this.send<void>("PUT", `/entries/${id}`, entry);
  deleteEntry = (id: string) => this.send<void>("DELETE", `/entries/${id}`);
  coverage = (part: Part, on: string) => this.get<Coverage>(`/coverage?part=${part}&on=${on}`);

  expenses = () => this.get<Expense[]>("/expenses");
  expense = (id: string) => this.get<Explained>(`/expenses/${id}`);
  preview = (expense: ExpenseDetails & { key: number }) =>
    this.send<Explained & { coverage: Coverage }>("POST", "/expenses/preview", expense);
  addExpense = (expense: ExpenseDetails & { key: number }) =>
    this.send<{ id: string }>("POST", "/expenses", expense);
  deleteExpense = (id: string) => this.send<void>("DELETE", `/expenses/${id}`);
  year = (year: number) => this.get<Year>(`/years/${year}`);

  handover = () => this.get<Handover>("/handover");
}
