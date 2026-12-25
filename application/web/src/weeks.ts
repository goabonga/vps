// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The weeks are named by their Monday, as YYYY-MM-DD. All in UTC: no clock changes them. */

const DAY = 86_400_000;

function time(week: string): number {
  return Date.parse(`${week}T00:00:00Z`);
}

export function isDay(text: string): boolean {
  return /^20\d\d-\d\d-\d\d$/.test(text) && !Number.isNaN(time(text));
}

/** The Monday of the week of a day. */
export function mondayOf(day: string): string {
  const weekday = (new Date(time(day)).getUTCDay() + 6) % 7;
  return new Date(time(day) - weekday * DAY).toISOString().slice(0, 10);
}

export function addWeeks(week: string, count: number): string {
  return new Date(time(week) + count * 7 * DAY).toISOString().slice(0, 10);
}

/** How many weeks from one to the other. */
export function between(first: string, last: string): number {
  return Math.round((time(last) - time(first)) / (7 * DAY));
}

export function range(first: string, last: string): string[] {
  return Array.from({ length: Math.max(0, between(first, last) + 1) }, (_, index) =>
    addWeeks(first, index),
  );
}

/** The number that calendars print, as ISO 8601 counts it: the one of its Thursday. */
export function numberOf(week: string): number {
  const thursday = new Date(time(week) + 3 * DAY);
  const start = Date.UTC(thursday.getUTCFullYear(), 0, 1);
  return Math.floor((thursday.getTime() - start) / (7 * DAY)) + 1;
}

/** "W37". */
export function short(week: string): string {
  return `W${numberOf(week)}`;
}

const dayMonth = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const month = new Intl.DateTimeFormat("en-GB", { month: "short", timeZone: "UTC" });
const full = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });

export function dayOf(week: string): string {
  return dayMonth.format(time(week));
}

export function monthOf(week: string): string {
  return month.format(time(week));
}

export function longDay(day: string): string {
  return full.format(time(day));
}

/** "W37 (13 Sept)". */
export function named(week: string): string {
  return `${short(week)} (${dayOf(week)})`;
}

/** "W37 to W39, W42": the weeks that follow each other are told together. */
export function told(weeks: string[]): string {
  const runs: string[][] = [];
  for (const week of weeks) {
    const run = runs.at(-1);
    if (run && between(run.at(-1) ?? week, week) === 1) {
      run.push(week);
    } else {
      runs.push([week]);
    }
  }
  return runs
    .map((run) => {
      const [first = "", last = ""] = [run[0], run.at(-1)];
      return run.length > 2
        ? `${short(first)} to ${short(last)}`
        : run.map((week) => short(week)).join(", ");
    })
    .join(", ");
}

/** "03-15" as "15/03": the day, then the month. */
export function dayAndMonth(day: string): string {
  return day.split("-").reverse().join("/");
}

/** "15/3" as "03-15", or nothing when it is not a day of every year. */
export function dayFrom(text: string): string | undefined {
  const [, day = "", month = ""] = /^\s*(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*$/.exec(text) ?? [];
  const value = `${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
  const date = new Date(`2001-${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(5, 10) === value
    ? value
    : undefined;
}

/** The season that comes: from its spring once the autumn is there. */
export function nextSeason(today: Date): { first: string; last: string } {
  const year = today.getUTCFullYear() + (today.getUTCMonth() >= 7 ? 1 : 0);
  return { first: mondayOf(`${year}-05-10`), last: mondayOf(`${year}-11-22`) };
}
