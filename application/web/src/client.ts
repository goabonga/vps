// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The routes of veillée, as the api answers them. */

export type Level = "ok" | "note" | "ask" | "out";
export type Choice = "go" | "no" | "";

export interface Profile {
  trades: string[];
  postcode: string;
  town: string;
  radius: number;
  turnover: number | null;
  qualifications: string[];
  refused: string[];
}

export interface Understood extends Profile {
  /** The words that say each part: a part without words is supposed, or missing. */
  said: Record<string, string>;
  namesakes: { town: string; postcode: string; department: string }[];
}

export interface Finding {
  code: string;
  level: Level;
  values: Record<string, string | number>;
  quote: string;
}

export interface Task {
  code: string;
  quote: string;
}

export interface Lot {
  number: string;
  title: string;
  amount: number | null;
  mine: boolean;
}

export interface Notice {
  id: string;
  title: string;
  buyer: string;
  published: string;
  deadline: string;
  days: number;
  group: "evening" | "ask" | "out";
  reason: string;
  near: boolean;
  kilometres: number | null;
  findings: Finding[];
  tasks: Task[];
  lots: Lot[];
  documents: string;
  new: boolean;
}

export interface Answer {
  stages: { code: string; count: number }[];
  evening: Notice[];
  ask: Notice[];
  near: Notice[];
  reasons: Record<string, number>;
  others: Notice[];
}

export interface Reading {
  done_at: string | null;
  failing: boolean;
}

export interface Trade {
  slug: string;
  label: string;
}

export interface Example {
  text: string;
  profile: Profile;
  answer: Answer;
}

export interface Space {
  profile: Profile;
  answer: Answer;
  reading: Reading;
  choices: Record<string, Choice>;
}

/** What went wrong, in a word that the page translates. */
export class ApiError extends Error {
  readonly code: string;

  constructor(code: string) {
    super(code);
    this.code = code;
  }
}

const CODES: Record<number, string> = {
  401: "unknown_link",
  422: "invalid",
  429: "too_many_requests",
  503: "unavailable",
};

export class Client {
  private readonly url: string;

  constructor(url: string) {
    this.url = url;
  }

  private async call<T>(
    method: string,
    path: string,
    { body, key, signal }: { body?: unknown; key?: string; signal?: AbortSignal } = {},
  ): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${this.url}/api/veillee${path}`, {
        method,
        signal,
        headers: {
          ...(body === undefined ? {} : { "Content-Type": "application/json" }),
          ...(key ? { Authorization: `Bearer ${key}` } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error) {
      if (signal?.aborted) {
        throw error;
      }
      throw new ApiError("offline");
    }
    if (!response.ok) {
      throw new ApiError(CODES[response.status] ?? "unknown");
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  trades(signal?: AbortSignal) {
    return this.call<Trade[]>("GET", "/trades", { signal });
  }
  example(signal?: AbortSignal) {
    return this.call<Example>("GET", "/example", { signal });
  }
  understand(text: string) {
    return this.call<Understood>("POST", "/understand", { body: { text } });
  }
  sort(profile: Profile) {
    return this.call<{ answer: Answer; reading: Reading }>("POST", "/sort", { body: profile });
  }
  open(profile: Profile) {
    return this.call<{ key: string }>("POST", "/spaces", { body: profile });
  }
  space(key: string, signal?: AbortSignal) {
    return this.call<Space>("GET", "/space", { key, signal });
  }
  change(key: string, profile: Profile) {
    return this.call<void>("PUT", "/space", { key, body: profile });
  }
  remove(key: string) {
    return this.call<void>("DELETE", "/space", { key });
  }
  choose(key: string, notice: string, choice: Choice) {
    return this.call<void>("PUT", `/space/choices/${notice}`, { key, body: { choice } });
  }
}
