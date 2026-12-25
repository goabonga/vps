// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Amounts are integers of cents, from the api to the screen: no fraction of a euro is added. */

const WHOLE = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const DAY = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });

export function euros(cents: number): string {
  const amount = Math.abs(cents);
  const units = WHOLE.format(Math.trunc(amount / 100));
  return `${cents < 0 ? "−" : ""}€${units}.${String(amount % 100).padStart(2, "0")}`;
}

export function whole(value: number): string {
  return WHOLE.format(value);
}

/**
 * The cents of an amount that somebody types, NaN when it is not one. A comma before three digits
 * separates the thousands; before one or two, it is a decimal comma, as an invoice in France has.
 */
export function centsOf(text: string): number {
  const typed = text.replace(/[\s€]/g, "").replace(/,(?=\d{3}(?!\d))/g, "");
  const found = /^([-−]?)(\d{1,9})(?:[.,](\d{1,2}))?$/.exec(typed);
  if (!found) {
    return NaN;
  }
  const cents = Number(found[2]) * 100 + Number((found[3] ?? "").padEnd(2, "0"));
  return found[1] && cents ? -cents : cents;
}

export function day(iso: string): string {
  return DAY.format(new Date(`${iso}T00:00:00Z`));
}

/** The number of a day, to place it on a line. */
export function dayNumber(iso: string): number {
  return Date.parse(`${iso}T00:00:00Z`) / 86_400_000;
}

/** How long a number of days is, whatever its direction. */
export function span(days: number): string {
  const count = Math.abs(days);
  if (count < 60) {
    return `${count} day${count > 1 ? "s" : ""}`;
  }
  const months = Math.round(count / 30.4);
  return months < 24 ? `${months} months` : `${Math.floor(count / 365.25)} years`;
}

export function inDays(days: number): string {
  if (days === 0) {
    return "today";
  }
  return days < 0 ? `${span(days)} ago` : `in ${span(days)}`;
}

/** The day of today where the browser is. */
export function today(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
