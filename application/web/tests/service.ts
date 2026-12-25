// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { vi } from "vitest";

import type { Account, Consumption, Model, Offer, Subscription, Task } from "../src/api";

export function model(id: string, task: Task, rest: Partial<Model["inference"]> = {}): Model {
  return {
    id,
    inference: {
      title: `Title of ${id}`,
      task,
      route: "/v1/chat/completions",
      abilities: [],
      context: null,
      license: "MIT",
      attribution: null,
      origin: "Somewhere.",
      repository: `example/${id}`,
      revision: "abc",
      megabytes: 2000,
      credits: 0.05,
      per: "1000 tokens",
      start_credits: 0,
      hardware: "cpu-upgrade",
      machine: "asleep",
      waits_for: null,
      start_seconds: null,
      tried: null,
      voices: null,
      pipeline: null,
      ...rest,
    },
  };
}

export const offer: Offer = {
  name: "Example",
  plans: [
    { name: "starter", title: "Starter", month: 900, year: 9000, credits: 100, per_minute: 20 },
    { name: "pro", title: "Pro", month: 2900, year: 29000, credits: 500, per_minute: 60 },
  ],
  currency: "eur",
  note: "Example prices.",
  terms_version: "2026-12-24",
  grace_days: 7,
  open: { accounts: true, payment: true },
  keep_minutes: 60,
  wait_seconds: 60,
  models: [
    model("small-chat", "chat", {
      abilities: ["stream", "vision"],
      machine: "ready",
      start_seconds: 42,
      tried: "24 December 2026, 2 threads.",
    }),
    model("large-chat", "chat", {
      megabytes: 20_000,
      start_credits: 7.5,
      hardware: "l40sx1",
      machine: "on request",
      license: "Apache-2.0",
    }),
    model("closed-chat", "chat", { machine: "unavailable", waits_for: "license" }),
    model("some-embedding", "embeddings", { route: "/v1/embeddings", megabytes: 500 }),
    model("some-voice", "speech", { route: "/v1/audio/speech", voices: ["anna", "paul"] }),
    model("sky", "images", {
      route: "/v1/images/",
      per: "picture",
      megabytes: 0,
      repository: null,
    }),
  ],
};

export function account(changes: Partial<Subscription> = {}): Account {
  return {
    email: "you@customer.example",
    subscription: {
      state: "active",
      opens: true,
      until: "2027-01-24T10:00:00+00:00",
      plan: "starter",
      period: "month",
      started_at: "2026-12-24T10:00:00+00:00",
      order: "0b0e",
      may_withdraw: false,
      must_ask_delivery: false,
      ...changes,
    },
  };
}

export const nobody = account({
  state: "none",
  opens: false,
  until: null,
  plan: null,
  period: null,
});

export const consumption: Consumption = {
  month: {
    plan: "starter",
    limit: 100,
    used: 12.5,
    ends_at: "2027-01-24T10:00:00+00:00",
    per_minute: 20,
  },
  closed: null,
  keys: [
    {
      id: "k1",
      name: "shop",
      hint: "wxyz",
      monthly_limit: 50,
      used: 12.5,
      created_at: "2026-12-24T10:00:00+00:00",
      revoked: false,
      used_on: null,
    },
  ],
  days: [{ day: "2026-12-24", model: "sky", requests: 13, failed: 1, credits: 12 }],
};

/** An error of the api, in place of an answer. */
export class Refusal {
  readonly status: number;
  readonly code: string;
  readonly message: string;

  constructor(status: number, code: string, message = "") {
    this.status = status;
    this.code = code;
    this.message = message;
  }
}

type Answer = unknown | (() => unknown);

/** Answers "GET /chevetre/account" and the like. What is not given is away. */
export function serve(answers: Record<string, Answer>) {
  const all: Record<string, Answer> = {
    "GET /inference/offer": offer,
    "GET /inference/consumption": consumption,
    "GET /health": { status: "ok" },
    "GET /version": { version: "9.9.9" },
    ...answers,
  };
  const fetchMock = vi.fn((url: string, options: RequestInit = {}) => {
    const path = new URL(url, "http://page.test").pathname.replace("/api/", "/");
    const answer = all[`${options.method ?? "GET"} ${path}`];
    const body: unknown = typeof answer === "function" ? (answer as () => unknown)() : answer;
    if (body instanceof Response) {
      return Promise.resolve(body);
    }
    if (body instanceof Refusal) {
      const said = body.message
        ? { error: { code: body.code, message: body.message } }
        : { detail: { code: body.code, message: "" } };
      const headers = { "Retry-After": "7" };
      return Promise.resolve(new Response(JSON.stringify(said), { status: body.status, headers }));
    }
    return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 503 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  /** What the page sent to a route. */
  const sent = (method: string, path: string): unknown[] =>
    fetchMock.mock.calls
      .filter(([url, options]) => url.split("?")[0].endsWith(path) && options?.method === method)
      .map(([, options]) =>
        typeof options?.body === "string" ? (JSON.parse(options.body) as unknown) : options?.body,
      );
  return { fetchMock, sent };
}
