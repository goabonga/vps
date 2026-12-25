// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The legal time of mainland France, whatever the time zone of the browser.
 *
 * An instant is a number of milliseconds since 1970 in UTC. A wall time is what a clock of the
 * house shows: a date and a number of minutes since midnight. Twice a year they do not agree: a
 * night of March has no 2:30, and a night of October has two.
 */

export const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;
export const DAY_MINUTES = 1440;

/** What the clock of the house shows. */
export interface Wall {
  /** Such as 2026-10-25. */
  date: string;
  /** Minutes since midnight, from 0 to 1439. */
  minute: number;
}

/** The last Sunday of a month (0 is January), at 1:00 UTC: when Europe changes its clocks. */
function change(year: number, month: number): number {
  const last = new Date(Date.UTC(year, month + 1, 0));
  return Date.UTC(year, month, last.getUTCDate() - last.getUTCDay(), 1);
}

const changes = new Map<number, [number, number]>();

/** The two clock changes of a year: to the summer time, then back. */
export function clockChanges(year: number): [number, number] {
  let known = changes.get(year);
  if (!known) {
    known = [change(year, 2), change(year, 9)];
    changes.set(year, known);
  }
  return known;
}

/** How many minutes the clocks are ahead of UTC: 60 in winter, 120 in summer. */
export function offsetAt(instant: number): number {
  const [summer, winter] = clockChanges(new Date(instant).getUTCFullYear());
  return instant >= summer && instant < winter ? 120 : 60;
}

/** What the clock of the house shows at an instant. */
export function wallAt(instant: number): Wall {
  const shown = instant + offsetAt(instant) * MINUTE;
  const midnight = Math.floor(shown / (24 * HOUR)) * 24 * HOUR;
  return {
    date: new Date(midnight).toISOString().slice(0, 10),
    minute: Math.floor((shown - midnight) / MINUTE),
  };
}

/**
 * The instants when the clock shows a time: two in the hour that October repeats, else one. In the
 * hour that March skips, it is the instant that a clock left unchanged would show.
 */
export function instantsOf(date: string, minute: number): number[] {
  const shown = Date.parse(`${date}T00:00:00Z`) + minute * MINUTE;
  const winter = shown - 60 * MINUTE;
  const summer = shown - 120 * MINUTE;
  const found = [];
  if (offsetAt(summer) === 120) found.push(summer);
  if (offsetAt(winter) === 60) found.push(winter);
  return found.length ? found : [winter];
}

/** The first instant when the clock shows a time. */
export function instantOf(date: string, minute: number): number {
  return instantsOf(date, minute)[0]!;
}

/** Adds days to a date, on the calendar. */
export function addDays(date: string, days: number): string {
  return new Date(Date.parse(`${date}T00:00:00Z`) + days * 24 * HOUR).toISOString().slice(0, 10);
}

/** How many days separate two dates. */
export function daysBetween(from: string, to: string): number {
  return Math.round(
    (Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / (24 * HOUR),
  );
}

/** 0 is Monday, 6 is Sunday. */
export function weekday(date: string): number {
  return (new Date(`${date}T00:00:00Z`).getUTCDay() + 6) % 7;
}

/** A day of 23, 24 or 25 hours: its first instant, and the first one of the next day. */
export function dayBounds(date: string): [number, number] {
  return [instantOf(date, 0), instantOf(addDays(date, 1), 0)];
}
