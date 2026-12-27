// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Finding, Task } from "./client";

const NUMBER = new Intl.NumberFormat("en-GB");
const DAY = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "long",
  timeZone: "Europe/Paris",
});
const HOUR = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/Paris",
});

export function euros(amount: string | number | null | undefined): string {
  return `€${NUMBER.format(Number(amount ?? 0))}`;
}

/** "Fri 29 January". */
export function dayOf(moment: string): string {
  return DAY.format(new Date(moment)).replace(",", "");
}

export function hourOf(moment: string): string {
  return HOUR.format(new Date(moment));
}

export function count(number: number, one: string, many: string): string {
  return `${NUMBER.format(number)} ${number === 1 ? one : many}`;
}

/** "Lot 6", or "This contract" when it has no lots. */
function lot(finding: Finding): string {
  return finding.values.lot ? `Lot ${finding.values.lot}` : "This contract";
}

const SENTENCES: Record<string, (finding: Finding) => string> = {
  "trade-named": (f) =>
    String(f.values.lot).includes(" ")
      ? `Lots ${f.values.lot} name your trade.`
      : `${lot(f)} names your trade: ${f.values.trade}.`,
  "trade-unsure": (f) =>
    f.values.by === "code"
      ? `${lot(f)} does not name your trade: only its official code matches.`
      : `${lot(f)} only names your trade in its description.`,
  "trade-shared": (f) =>
    `${lot(f)} mixes your trade with others (${f.values.others}). You need a partner or a subcontractor.`,
  "trade-whole": () =>
    "One contract without lots: your trade is only a part of it, and you would have to bid for everything.",
  "trade-none": (f) =>
    f.values.lots ? `None of its ${f.values.lots} lots is your trade.` : "It is not your trade.",
  refused: (f) => `You refuse “${f.values.word}”, and its title is about it.`,
  "refused-maybe": (f) =>
    `You refuse “${f.values.word}”, and the text mentions it: is it the work, or what is around it?`,
  "place-site": (f) =>
    f.level === "out"
      ? `The work is ${f.values.kilometres} km away, and you stop at ${f.values.radius} km.`
      : Number(f.values.kilometres) < 3
        ? "The work is in your town, or very near."
        : `The work is ${f.values.kilometres} km from you.`,
  "place-buyer": (f) =>
    f.level === "ok"
      ? `The buyer is ${f.values.kilometres} km away. The address of the work is not readable in the notice.`
      : `The buyer is ${f.values.kilometres} km away, and the notice does not clearly say where the work is.`,
  "place-unknown": (f) =>
    `The notice does not say where the work is, only the French department (${f.values.departments}).`,
  deadline: (f) =>
    f.level === "out"
      ? "Too late: less than three whole days are left."
      : f.level === "ask"
        ? `Only ${f.values.days} days are left: is it feasible?`
        : `${f.values.days} days are left to answer.`,
  "deadline-moved": () =>
    "The date shown is near or over, but a correction gives another one: read it.",
  corrected: (f) =>
    f.quote
      ? `A correction (${f.values.notice}) changed the notice.`
      : `A correction (${f.values.notice}) changed the notice. Its text is not readable here.`,
  size: (f) => `${amount(f)}: ${f.values.share}% of your year.`,
  "size-heavy": (f) => `${amount(f)}: ${f.values.share}% of your year. Can you carry it alone?`,
  "size-out": (f) =>
    `${amount(f)}: ${f.values.share}% of your turnover, more than a whole year of work.`,
  "size-alone": (f) => `${amount(f)}. Give your turnover to have the size judged.`,
  "size-unknown": (f) =>
    f.values.total
      ? `The amount of your lot is not published (${euros(f.values.total)} for the ${f.values.lots} lots).`
      : "The amount is not published: the size could not be judged.",
  "qualification-owned": () => "It asks for a qualification that you have.",
  qualification: () =>
    "It mentions a qualification that you did not give. Does the buyer accept an equivalent?",
  reserved: () => "Reserved for sheltered employers and firms that bring people back to work.",
  restricted: () => "Two rounds: you apply first, and only the firms that are kept give a price.",
  framework: () => "Framework agreement: the amount is a ceiling, not a promise of orders.",
  visit: () => "A visit is compulsory: without it, the bid is rejected.",
  "visit-gone": () => "The compulsory visit seems to be over. Is another date planned?",
  again: () => "Already published once without finding a firm: less competition, or a trap.",
};

function amount(finding: Finding): string {
  const { amount, yearly, months } = finding.values;
  return Number(months) > 12
    ? `${euros(amount)} over ${months} months, so ${euros(yearly)} a year`
    : euros(amount);
}

/** A finding, in a sentence. The quote is shown beside it. */
export function sentence(finding: Finding): string {
  return SENTENCES[finding.code]?.(finding) ?? finding.code;
}

const LIST = new Intl.ListFormat("en-GB");

/** One sentence for all the lots that name the trade. */
export function gathered(findings: Finding[]): Finding[] {
  const named = findings.filter((finding) => finding.code === "trade-named");
  if (named.length < 2) {
    return findings;
  }
  const lot = LIST.format(named.map((finding) => String(finding.values.lot)));
  const rest = findings.filter((finding) => finding.code !== "trade-named");
  return [{ ...named[0], values: { ...named[0].values, lot } }, ...rest];
}

/** Said again under the sentence only when it adds something. */
export function hasQuote(finding: Finding): boolean {
  if (finding.code === "place-buyer" && finding.level === "ok") {
    return false;
  }
  return finding.quote !== "" && !["trade-named", "place-site"].includes(finding.code);
}

const TASKS: Record<string, string> = {
  rules: "Download the file and read the rules of the consultation, which have the last word",
  visit: "Make an appointment for the compulsory visit",
  "visit-maybe": "Decide whether you visit the site",
  candidate:
    "The application: the forms DC1 (who bids) and DC2 (what the firm can do), or the DUME, the European form that replaces both",
  references: "Your comparable jobs, with dates and amounts",
  turnover: "Your turnovers",
  insurance: "Your certificate of insurance",
  staff: "Your staff and their qualifications",
  tools: "Your equipment",
  method: "The technical proposal: how, with whom, in how long",
  price: "The price: the price list or the form of commitment that is in the file",
  send: "Send it online the day before, not in the last hour",
};

/** What the files of the buyers call it, to find it there. */
export const TERMS: Record<string, string> = {
  rules: "règlement de la consultation",
  method: "mémoire technique",
  price: "acte d’engagement",
};

export function taskOf(task: Task): string {
  return TASKS[task.code] ?? task.code;
}

export const STAGES: Record<string, { label: string; fell: string }> = {
  open: { label: "open notices", fell: "" },
  area: { label: "within your reach", fell: "too far" },
  trade: { label: "with a lot for you", fell: "without a lot of your trade" },
  possible: { label: "that nothing rules out", fell: "ruled out: size, date or your refusals" },
  evening: { label: "worth an evening", fell: "with a question to ask first" },
};

export const REASONS: Record<string, string> = {
  "trade-none": "without a lot of your trade",
  "trade-whole": "one contract for every trade",
  refused: "what you refuse",
  deadline: "too late",
  "size-out": "bigger than your year",
  reserved: "reserved for sheltered work",
  "place-site": "too far",
  "place-buyer": "too far",
};

const ERRORS: Record<string, string> = {
  offline: "The server does not answer. Check your connection, then try again.",
  unavailable: "The service is away for a moment. Try again in a minute.",
  too_many_requests: "Too many requests at once. Wait a few minutes.",
  unknown_link: "This link opens nothing: it was deleted, or it is incomplete.",
  invalid: "An answer of the form is not accepted. Check the postal code.",
};

export function errorOf(error: unknown): string {
  const code = error instanceof Error ? error.message : "";
  return ERRORS[code] ?? "Something went wrong. Try again.";
}
