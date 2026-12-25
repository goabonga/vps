// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import type { Notice } from "../src/client";
import { free, messageFor, planOf, reach, seatsOf } from "../src/plan";
import { event } from "./event";

const plan = planOf(event());

describe("seatsOf", () => {
  it("shows a proposal before it is applied", () => {
    const change = { volunteer_id: "bob", added: ["bar"], removed: ["door"], facts: [] };
    const seats = seatsOf(plan, [change]);

    const shown = (id: string) => seats.get(id)?.map((one) => [one.person.id, one.status]);
    expect(shown("bar")).toEqual([
      ["ana", "absent"],
      ["bob", "coming"],
    ]);
    expect(shown("door")).toEqual([["bob", "leaving"]]);
  });

  it("does not count the absent nor the ones who leave", () => {
    const shift = plan.shifts.get("bar")!;

    expect(free(shift, seatsOf(plan, []).get("bar")!)).toBe(1);
  });
});

describe("messageFor", () => {
  const notice: Notice = {
    id: "n",
    volunteer_id: "bob",
    added: ["bar"],
    removed: ["door"],
    created_at: "",
    told_at: null,
    seen_at: null,
  };

  it("tells both changes and gives the link of this person only", () => {
    const message = messageFor(plan, notice);

    expect(message).toContain("Added: Bar (Hall), Saturday 12 June, 18:00 – 02:00.");
    expect(message).toContain("No longer yours: Door, Saturday 12 June, 17:30 – 21:00.");
    expect(message).toContain("#/volunteer/piedleve_volunteer_bob");
    expect(message).not.toContain("piedleve_volunteer_ana");
  });
});

describe("reach", () => {
  it.each([
    ["06 39 98 00 01", { phone: "0639980001" }],
    ["+33 (0)6.39-98", { phone: "+33063998" }],
    ["nour@example.org", { mail: "nour@example.org" }],
    ["a@b.org?bcc=x@y.org", {}],
    ["javascript:alert(1)", {}],
    ["ask Paul", {}],
    ["", {}],
  ])("reads %s", (contact, expected) => {
    expect(reach(contact)).toEqual(expected);
  });
});
