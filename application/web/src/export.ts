// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The state of the work, to keep or to give: a text and a spreadsheet, made in the browser. */

import type { Fault, Site } from "./client";
import rgaa from "./rgaa.json";
import { count, day } from "./stitches";
import { IMPACTS, PROOFS, wordsOf } from "./who";

export const DISCLAIMER =
  "This document describes work in progress. It is not an audit, nor an accessibility statement, " +
  "nor a proof of conformity: automatic tools only see some of the faults.";

export interface Sorted {
  questions: Fault[];
  open: Fault[];
  doubts: Fault[];
  fixed: Fault[];
  dismissed: Fault[];
}

const WEIGHT = { critical: 0, serious: 1, moderate: 2, minor: 3 };
const weight = (fault: Fault) => (fault.impact ? WEIGHT[fault.impact] : 4);

/** What came back first, then what stops people the most, then what is found the most often. */
function first(one: Fault, other: Fault): number {
  return (
    Number(other.state === "returned") - Number(one.state === "returned") ||
    weight(one) - weight(other) ||
    other.occurrences - one.occurrences ||
    one.number - other.number
  );
}

export function sort(site: Site): Sorted {
  const asked = (fault: Fault) => fault.maybe !== null || fault.asked_by.length > 0;
  const of = (...states: Fault["state"][]) =>
    site.faults.filter((fault) => states.includes(fault.state)).sort(first);
  return {
    questions: site.faults.filter((fault) => fault.maybe),
    open: of("open", "returned", "claimed"),
    doubts: of("doubt"),
    // Not before a person says whether it is not simply somewhere else.
    fixed: of("fixed").filter((fault) => !asked(fault)),
    dismissed: of("dismissed"),
  };
}

export interface Coverage {
  touched: string[];
  untouched: string[];
}

/** The criteria of the RGAA that a rule was about. Being touched is far from being checked. */
export function coverage(site: Site): Coverage {
  const seen = new Set(site.reports.flatMap((report) => report.criteria));
  const all = Object.keys(rgaa.criteria);
  return {
    touched: all.filter((one) => seen.has(one)),
    untouched: all.filter((one) => !seen.has(one)),
  };
}

export const criterion = (number: string): string =>
  (rgaa.criteria as Record<string, string>)[number] ?? "";

export function tools(site: Site): string[] {
  return [...new Set(site.reports.flatMap((report) => report.tools))].sort();
}

function line(fault: Fault): string {
  const words = wordsOf(fault);
  const criteria = fault.rgaa.length ? ` (RGAA ${fault.rgaa.join(", ")})` : "";
  const where = count(fault.open_pages, "page");
  return [
    `- F-${fault.number} ${words.title}${criteria}, in ${fault.component || "the page"}, ${where}.`,
    words.who && ` ${words.who}`,
    fault.state === "claimed" && " Said to be corrected, not checked yet.",
  ]
    .filter(Boolean)
    .join("");
}

export function toText(site: Site, today: string): string {
  const { open, doubts, questions, fixed, dismissed } = sort(site);
  const { touched, untouched } = coverage(site);
  const last = site.reports.at(-1);
  const part = (title: string, lines: string[]) =>
    lines.length ? ["", `## ${title}`, "", ...lines] : [];
  return [
    `# ${site.name}: state of the accessibility work on ${day(today)}`,
    "",
    DISCLAIMER,
    ...part("What was looked at", [
      last
        ? `${count(site.reports.length, "report")}, the last one on ${day(last.taken_at)}.`
        : "No report.",
      `Tools: ${tools(site).join(", ") || "none"}.`,
      `Pages: ${site.pages.map((page) => page.path).join(", ") || "none"}.`,
    ]),
    ...part("Known faults, not corrected", open.map(line)),
    ...part("To be checked by a person", [
      ...doubts.map(line),
      ...questions.map(
        (fault) => `- F-${fault.number} may be the same fault as F-${fault.maybe!.number}.`,
      ),
    ]),
    ...part(
      "Corrected",
      fixed.map(
        (fault) =>
          `- F-${fault.number} ${wordsOf(fault).title}. ${PROOFS[fault.proof ?? "absent"]}`,
      ),
    ),
    ...part(
      "Set aside",
      dismissed.map((fault) => `- F-${fault.number} ${wordsOf(fault).title}. ${fault.reason}`),
    ),
    ...part("What the tools did not look at", [
      `The rules that were run are about ${touched.length} of the 106 criteria of the RGAA 4.1, the French accessibility standard, most often in part only.`,
      `No tool looked at anything for: ${untouched.join(", ")}.`,
    ]),
    "",
  ].join("\n");
}

/** A spreadsheet runs a cell that starts with one of these signs: it is made a text again. */
function cell(value: string | number): string {
  const text = String(value).replace(/\s+/g, " ");
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return `"${safe.replaceAll('"', '""')}"`;
}

const STATES: Record<Fault["state"], string> = {
  open: "to correct",
  returned: "back again",
  claimed: "said to be corrected",
  doubt: "to check",
  fixed: "corrected",
  dismissed: "set aside",
};

export function toCsv(site: Site): string {
  const rows = site.faults.map((fault) => {
    const words = wordsOf(fault);
    return [
      `F-${fault.number}`,
      STATES[fault.state],
      words.title,
      words.who,
      fault.impact ? IMPACTS[fault.impact] : "",
      fault.component,
      fault.open_pages,
      fault.occurrences,
      fault.rgaa.join(" "),
      fault.wcag.join(" "),
      fault.rule ?? "found by a person",
      fault.reason,
    ];
  });
  const head = [
    "Number",
    "State",
    "Fault",
    "Who cannot do what",
    "Severity",
    "Component",
    "Pages",
    "Occurrences",
    "RGAA",
    "WCAG",
    "Rule",
    "Reason",
  ];
  // The mark at the start tells Excel that the accents are in UTF-8.
  return `\uFEFF${[head, ...rows].map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;
}
