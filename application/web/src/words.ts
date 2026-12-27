// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Due, Entry, Guarantee, NewEntry, Part } from "./client";

export const PART: Record<Part, string> = {
  roof: "Roof",
  facade: "Façades",
  structure: "Structure",
  stairs: "Stairs",
  lift: "Lift",
  pipes: "Pipes",
  electricity: "Electricity",
  heating: "Heating",
  doors: "Doors, garage",
  cellar: "Cellars",
  outside: "Courtyard",
  building: "Whole building",
};

/** What runs for a part of the building. */
export type State = "guarantee" | "contract" | "noted" | "empty";

export const STATE: Record<State, string> = {
  guarantee: "guarantee runs",
  contract: "contract runs",
  noted: "nothing runs",
  empty: "nothing noted",
};

export const KIND: Record<NewEntry["kind"], string> = {
  work: "Works",
  contract: "Contract",
  check: "Check",
  event: "Event",
};

export const GUARANTEE: Record<Guarantee, string> = {
  completion: "Completion guarantee (1 year)",
  equipment: "Equipment guarantee (2 years)",
  ten_year: "Ten-year guarantee (10 years)",
};

/** The words of the law, for the letter to the company. */
export const GUARANTEE_IN_FRENCH: Record<Guarantee, string> = {
  completion: "garantie de parfait achèvement",
  equipment: "garantie de bon fonctionnement",
  ten_year: "garantie décennale",
};

export const DUE: Record<Due["what"], string> = {
  completion: "End of the one-year guarantee",
  equipment: "End of the two-year guarantee",
  ten_year: "End of the ten-year guarantee",
  leave_by: "Last day to cancel",
  renews: "The contract renews itself, too late to cancel",
  contract_end: "End of the contract, without renewal",
  check: "Check to do again",
};

const ERROR: Record<string, string> = {
  unavailable: "The service does not answer. Nothing is lost: try again in a moment.",
  unknown_link:
    "This link opens nothing: it was replaced, the building was deleted, or a piece of it is missing.",
  read_only: "This link only lets you read.",
  invalid: "A value is missing or not accepted. Check the dates and the numbers.",
  same_name: "Two lots, or two keys, have the same name.",
  missing_share: "The share of a lot is missing in a key.",
  wrong_total: "The shares of this key do not add up to its total: correct them in “Lots”.",
  wrong_sum:
    "In this file, an expense is not shared as it should be: the file was changed or damaged.",
  not_a_file: "This file is not a handover from Main courante.",
  unknown_key: "This key does not exist any more.",
  changed: "Somebody else changed the lots in the meantime. Reload the page.",
  not_found: "This page does not exist any more.",
  too_large: "This is too long to be received.",
  too_slow: "The sending took too long.",
  too_many_requests: "Too many requests in a short time. Wait a little.",
  service_full: "The service is full for now: you can read, but it saves nothing more.",
  full: "This building has reached the number of lines allowed.",
};

export function errorText(code: string): string {
  return ERROR[code] ?? ERROR.unavailable!;
}

/** The first day that matters in an entry. */
export function startOf(entry: Entry | NewEntry): string {
  switch (entry.kind) {
    case "work":
      return entry.received_on;
    case "contract":
      return entry.starts_on;
    case "check":
      return entry.done_on.at(-1) ?? "";
    case "event":
      return entry.happened_on;
  }
}
