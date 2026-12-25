// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type CountLine, type Kind, type LoanState, type Reason, Refusal } from "./client";

export const KINDS: Record<Kind, string> = {
  promised: "promised",
  out: "out",
  late: "late",
  dirty: "to clean",
  broken: "to repair",
  missing: "missing",
};

export const REASONS: Record<Reason, string> = {
  dirty: "To clean or to dry",
  broken: "Broken, to repair",
  missing: "Missing",
};

export const STATES: Record<LoanState, string> = {
  promised: "Promised",
  out: "Out",
  late: "Late",
  expired: "Never came",
  closed: "Back",
  cancelled: "Cancelled",
};

const REFUSALS: Record<string, string> = {
  offline: "No network. Nothing is lost: try again when it is back, nothing is counted twice.",
  unavailable: "The service does not answer. Try again in a moment.",
  service_full: "The service is full for now.",
  too_many_requests: "Too many requests at once. Wait a little.",
  unknown_link: "This link opens nothing. It is not whole, or the shed was erased.",
  invalid: "Something is not valid. Read again what you typed.",
  not_enough: "There are not enough left on these days.",
  name_taken: "Something else already has this name.",
  was_lent: "This equipment is in a loan: set its quantity to 0 instead.",
  changed: "Somebody just changed it. Here is its new state.",
  unknown_hold: "This equipment is no longer aside.",
  already_sent:
    "This request is already saved, with something else in it. Look at the list of loans.",
  already_gone: "This loan already left, or it was cancelled.",
  already_signed: "This count is already signed.",
  signature_closed: "The time to sign is over. Ask the keeper to open it again.",
  not_out: "This loan is not out.",
  more_than_out: "This is more than what was still out.",
  more_than_stock: "This is more than what the shed owns.",
  nothing_counted: "Count at least one thing.",
  period_over: "The days of this loan are over. Change the date of return first.",
  past: "This day is over.",
  too_long: "A loan lasts 62 days at most.",
  too_far: "This is too far away: two years at most.",
  too_many: "The shed has reached its limit.",
};

/** What to say of an error, and of what was missing. */
export function explain(error: unknown, names: Record<string, string> = {}): string {
  const refusal = error instanceof Refusal ? error : new Refusal("unavailable");
  const text = REFUSALS[refusal.code] ?? "This is not possible.";
  const left = refusal.items.map((one) => `${names[one.item_id] ?? "?"}: ${one.free} free`);
  return left.length ? `${text} ${left.join(" · ")}.` : text;
}

/** A line of a count, as a person says it. */
export function counted(line: CountLine): string {
  if (line.went !== undefined) {
    return line.went === line.asked ? `${line.went}` : `${line.went} of ${line.asked} promised`;
  }
  const parts: [number | undefined, string][] = [
    [line.good, "in good state"],
    [line.dirty, "to clean"],
    [line.broken, "to repair"],
    [line.missing, "missing"],
    [line.still_out, "still out"],
  ];
  return parts
    .filter(([count]) => count)
    .map(([count, word]) => `${count} ${word}`)
    .join(", ");
}
