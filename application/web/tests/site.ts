// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** An invented site, as the api answers it. */

import type { Fault, FaultDetail, Site } from "../src/client";

export const SECRET = `reprise_owner_${"a".repeat(43)}`;

/** What a tool says when it was asked to speak French. */
export const FRENCH = "Les éléments doivent être corrects";

export function fault(values: Partial<Fault> = {}): Fault {
  return {
    number: 1,
    rule: "axe:link-name",
    title: "Links must have discernible text",
    impact: "serious",
    wcag: ["2.4.4"],
    rgaa: ["6.2"],
    who: "",
    component: "a.more",
    state: "open",
    proof: null,
    thread: "xx",
    occurrences: 12,
    open_pages: 3,
    closed_pages: 0,
    returns: 0,
    contradicted: false,
    last_seen: 2,
    fixed_at: null,
    since: "first",
    looks: 1,
    maybe: null,
    asked_by: [],
    reason: "",
    ...values,
  };
}

const report = (number: number, day: string) => ({
  number,
  taken_at: `2026-0${number}-${day}T09:00:00+00:00`,
  tools: ["axe-core 4.14.1"],
  pages: 3,
  occurrences: 20,
  criteria: ["1.1", "6.2"],
});

export const site: Site = {
  name: "The shop",
  example: false,
  role: "owner",
  keys: ["owner"],
  expires_at: "2027-12-24T09:00:00+00:00",
  reports: [report(1, "10"), report(2, "12")],
  pages: [{ path: "/", last: 2 }],
  faults: [
    fault(),
    fault({ number: 2, rule: "axe:unheard-of", title: FRENCH, wcag: ["1.3.1"] }),
    fault({ number: 3, state: "returned", returns: 1, impact: "minor", rule: "axe:label" }),
    fault({ number: 4, state: "fixed", proof: "gone", thread: "xo", rule: "axe:image-alt" }),
    fault({ number: 5, state: "fixed", thread: "xo", component: "a.old", asked_by: [6] }),
    fault({
      number: 6,
      thread: " x",
      component: "a.new",
      maybe: { number: 5, score: 55, reasons: ["text", "page"] },
    }),
    fault({ number: 7, state: "doubt", thread: "??", rule: "axe:color-contrast" }),
    fault({ number: 8, state: "dismissed", reason: "Measured by hand", rule: "axe:region" }),
    fault({
      number: 9,
      rule: null,
      title: "=The reading order is wrong",
      since: "person",
      thread: "..",
    }),
  ],
};

export const detail: FaultDetail = {
  ...fault({ looks: 2 }),
  pages: [
    {
      path: "/",
      count: 2,
      proof: null,
      report: 2,
      selector: "main > a",
      snippet: '<a class="more"></a>',
    },
    { path: "/shop", count: 0, proof: "passed", report: 1, selector: "a", snippet: "<a>" },
  ],
  marks: [
    { id: 1, report: 1, how: "new", score: 0, reasons: [], component: "a.plus" },
    { id: 2, report: 2, how: "alike", score: 84, reasons: ["link"], component: "a.more" },
  ],
  notes: [{ at: "2026-02-01T09:00:00+00:00", kind: "claimed", author: "Ines", text: "Done" }],
};
