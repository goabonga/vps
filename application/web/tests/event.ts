// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { vi } from "vitest";

import type { Answer, EventState, Volunteer } from "../src/client";

export function volunteer(name: string, more: Partial<Volunteer> = {}): Volunteer {
  const id = name.toLowerCase();
  return {
    id,
    name,
    contact: "",
    skills: [],
    circle: "",
    wishes: [],
    refuses: [],
    standby: false,
    secret: `piedleve_volunteer_${id}`,
    away: [],
    shifts: [],
    ...more,
  };
}

/** Ana, who has the bar, does not come. Bob is at the door, and Cléo is free. */
export function event(more: Partial<EventState> = {}): EventState {
  const away = {
    id: "away",
    starts_at: "2027-06-12T06:00",
    ends_at: "2027-06-13T06:00",
    unexpected: true,
  };
  return {
    name: "Meadow Fair",
    contact: "",
    rules: { pause: 30, rest: 540, day_limit: 480 },
    revision: 3,
    expires_at: "2027-06-27T02:00+00:00",
    posts: [
      { id: "p1", name: "Bar", place: "Hall", skill: "adult" },
      { id: "p2", name: "Door", place: "", skill: "" },
    ],
    shifts: [
      {
        id: "door",
        post_id: "p2",
        starts_at: "2027-06-12T17:30",
        ends_at: "2027-06-12T21:00",
        needed: 1,
        minimum: 1,
      },
      {
        id: "bar",
        post_id: "p1",
        starts_at: "2027-06-12T18:00",
        ends_at: "2027-06-13T02:00",
        needed: 1,
        minimum: 1,
      },
    ],
    volunteers: [
      volunteer("Ana", { shifts: ["bar"], away: [away] }),
      volunteer("Bob", { shifts: ["door"], contact: "06 39 98 00 02" }),
      volunteer("Cléo", { id: "cleo" }),
    ],
    notices: [],
    deserted: ["bar"],
    broken: [],
    ...more,
  };
}

export function answer(more: Partial<Answer> = {}): Answer {
  const fact = {
    rest: null,
    day: 480,
    event: 480,
    already_there: true,
    skill: "",
    wished: false,
    standby: false,
  };
  return {
    revision: 3,
    targets: [{ shift_id: "bar", free: [], stopped: { skill: 1, overlap: 2 } }],
    proposals: [
      {
        changes: [
          {
            volunteer_id: "bob",
            added: ["bar"],
            removed: ["door"],
            facts: [{ ...fact, shift_id: "bar", skill: "adult" }],
          },
          {
            volunteer_id: "cleo",
            added: ["door"],
            removed: [],
            facts: [{ ...fact, shift_id: "door", already_there: false, day: 210, event: 210 }],
          },
        ],
        missing: 0,
        under_minimum: 0,
        to_fill: 1,
        proven: true,
        lent: [],
      },
    ],
    ...more,
  };
}

interface Call {
  method: string;
  path: string;
  body: unknown;
  secret: string | null;
}

type Reply = unknown | ((call: Call) => unknown);

export class Refusal {
  constructor(
    readonly status: number,
    readonly detail: unknown,
  ) {}
}

/** Plays the api: a reply for each method and path. Gives the calls that it received. */
export function serve(replies: Record<string, Reply>): Call[] {
  const calls: Call[] = [];
  const all: Record<string, Reply> = {
    "GET /api/health": { status: "ok" },
    "GET /api/version": { version: "9.9.9" },
    ...replies,
  };
  vi.stubGlobal("fetch", (url: string, options: RequestInit = {}) => {
    const headers = new Headers(options.headers);
    const call: Call = {
      method: options.method ?? "GET",
      path: new URL(url, "http://page.test").pathname,
      body: options.body ? JSON.parse(String(options.body)) : undefined,
      secret: headers.get("Authorization"),
    };
    calls.push(call);
    const reply = all[`${call.method} ${call.path}`];
    const found = typeof reply === "function" ? (reply as (call: Call) => unknown)(call) : reply;
    if (found === undefined) {
      return Promise.resolve(new Response("{}", { status: 404 }));
    }
    if (found instanceof Refusal) {
      const body = JSON.stringify({ detail: found.detail });
      return Promise.resolve(new Response(body, { status: found.status }));
    }
    const body = found === null ? null : JSON.stringify(found);
    return Promise.resolve(new Response(body, { status: found === null ? 204 : 200 }));
  });
  return calls;
}
