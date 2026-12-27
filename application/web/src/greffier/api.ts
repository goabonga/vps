// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The answers of /api/greffier: see its schemas. */

export type Kind = "exact" | "floating" | "other";

export interface Round {
  position: number;
  started: string;
  ended: string;
  read: number;
  failed: string[];
  tags: number;
}

export interface Summary {
  log: { name: string; size: number; at: string; key: string; temporary: boolean } | null;
  last_round: Round | null;
  first_round_at: string | null;
  actions: number;
  tags: number;
  movements: Record<Kind, number>;
}

export interface Action {
  name: string;
  followed: boolean;
  last_read_at: string | null;
  failure: string;
  tags: number;
  exact_movements: number;
  floating_movements: number;
  last_movement_at: string | null;
}

export interface ActionDetail extends Action {
  first_read_at: string | null;
}

export interface Tag {
  name: string;
  kind: Kind;
  commit: string | null;
  first_seen_at: string;
  changed_at: string;
  position: number;
  movements: number;
}

export interface Event {
  position: number;
  event: "first" | "new" | "moved" | "deleted" | "returned";
  action: string;
  tag: string;
  kind: Kind;
  before: string | null;
  after: string | null;
  at: string;
  previous_read_at: string | null;
}

export interface Lookup {
  action: string;
  reference: string;
  last_read_at: string | null;
  failure: string;
  tag: Tag | null;
  similar: string | null;
  versions: string[];
  commit_tags: string[];
  events: Event[];
}

export interface PastCommit {
  status: "certain" | "between" | "unread";
  commit: string | null;
  event: Event;
  next_event: Event | null;
  last_read_at: string | null;
}

/** An answer that is not a success. 0 is for no answer at all. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`the api answered ${status}`);
    this.status = status;
  }
}

/** Calls the register of an api; the parameters without a value are left out. */
export class Register {
  readonly url: string;

  constructor(apiUrl: string) {
    this.url = `${apiUrl || window.location.origin}/api/greffier`;
  }

  /** The address of a path of the register. */
  address(path: string, parameters: Record<string, string | number | undefined> = {}): string {
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(parameters)) {
      if (value !== undefined && value !== "") {
        query.set(name, String(value));
      }
    }
    const text = query.toString();
    return `${this.url}${path}${text ? `?${text}` : ""}`;
  }

  async get<T>(
    path: string,
    parameters: Record<string, string | number | undefined> = {},
    signal?: AbortSignal,
  ): Promise<T> {
    let response: Response;
    try {
      response = await fetch(this.address(path, parameters), { signal });
    } catch (error) {
      if (signal?.aborted) {
        throw error;
      }
      throw new ApiError(0);
    }
    if (!response.ok) {
      throw new ApiError(response.status);
    }
    return (await response.json()) as T;
  }
}
