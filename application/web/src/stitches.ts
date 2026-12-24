// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The thread of a fault: what each report says of it, one letter each, as the api gives it. */

import type { Report } from "./client";

export type Stitch = "before" | "seen" | "doubt" | "partly" | "fixed" | "whole" | "away";

const STITCHES: Record<string, Stitch> = {
  " ": "before",
  x: "seen",
  "?": "doubt",
  "~": "partly",
  o: "fixed",
  "=": "whole",
  ".": "away",
};

export function stitches(thread: string): Stitch[] {
  return [...thread].map((letter) => STITCHES[letter] ?? "away");
}

const WORDS: Record<Stitch, string> = {
  before: "not reported yet",
  seen: "present",
  doubt: "the tool cannot tell",
  partly: "corrected on some of the pages",
  fixed: "corrected",
  whole: "not seen again",
  away: "not looked at",
};

/** The same thing in words, for who does not see the drawing. */
export function told(thread: string, reports: Report[]): string {
  return stitches(thread)
    .map((stitch, index) => ({ stitch, report: reports[index] }))
    .filter(({ stitch, report }) => stitch !== "before" && report)
    .map(({ stitch, report }) => `${day(report!.taken_at)}: ${WORDS[stitch]}`)
    .join("; ");
}

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" });
const SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

export const day = (date: string) => DAY.format(new Date(date));
export const shortDay = (date: string) => SHORT.format(new Date(date));

const NUMBER = new Intl.NumberFormat("en-GB");

/** "1 page", "0 pages", "8 pages". */
export function count(number: number, one: string, many = `${one}s`): string {
  return `${NUMBER.format(number)} ${number === 1 ? one : many}`;
}
