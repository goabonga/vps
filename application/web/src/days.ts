// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** A day as the api writes it, 2026-07-14. It has no time, so it never moves with a time zone. */
export type Day = string;

const UNIT = 86_400_000;

function moment(day: Day): number {
  return Date.parse(`${day}T00:00:00Z`);
}

export function plus(day: Day, count: number): Day {
  return new Date(moment(day) + count * UNIT).toISOString().slice(0, 10);
}

export function between(first: Day, last: Day): number {
  return Math.round((moment(last) - moment(first)) / UNIT);
}

/** From a Friday to a Monday: this one, even when it already started, or a later one. */
export function weekend(today: Day, later: number): [Day, Day] {
  const weekday = new Date(moment(today)).getUTCDay();
  // Days since the last Friday. The weekend ends with the Monday.
  const since = (weekday + 2) % 7;
  const friday = plus(today, since <= 3 ? -since : 7 - since);
  const first = plus(friday, 7 * later);
  return [first < today ? today : first, plus(first, 3)];
}

const SHORT = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

const LONG = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
  timeZone: "UTC",
});

const CLOCK = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

/** "Friday 5 June": some browsers put a comma after the day of the week. */
function plain(text: string): string {
  return text.replace(",", "");
}

export function short(day: Day): string {
  return plain(SHORT.format(moment(day)));
}

/** In a sentence: "Monday 4 January". */
export function long(day: Day): string {
  return plain(LONG.format(moment(day)));
}

/** Far away, with its year. */
export function full(day: Day): string {
  return `${long(day)} ${day.slice(0, 4)}`;
}

export function period(first: Day, last: Day): string {
  return first === last ? short(first) : `${short(first)} → ${short(last)}`;
}

/** When something was done, in the time of the person who reads. */
export function clock(time: string): string {
  return CLOCK.format(new Date(time));
}

export function since(day: Day, today: Day): string {
  const days = between(day, today);
  return days === 1 ? "since yesterday" : `for ${days} days`;
}
