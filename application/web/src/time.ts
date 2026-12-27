// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The hours of an event have no time zone: here, a moment is a number of minutes. */

const DAY = 24 * 60;
/** A shift at 2 in the morning belongs to the evening before. */
const DAY_STARTS_AT = 6 * 60;

export function minutes(moment: string): number {
  return Date.parse(`${moment.slice(0, 16)}Z`) / 60_000;
}

export function moment(value: number): string {
  return new Date(value * 60_000).toISOString().slice(0, 16);
}

export function dayOf(value: number): number {
  return Math.floor((value - DAY_STARTS_AT) / DAY);
}

export function dayStart(day: number): number {
  return day * DAY + DAY_STARTS_AT;
}

/** The clock of this device, which is where the event is on the day. */
export function now(): string {
  const date = new Date();
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

/** 18:30 */
export function hour(value: number): string {
  const inDay = ((value % DAY) + DAY) % DAY;
  const digits = (number: number) => String(number).padStart(2, "0");
  return `${digits(Math.floor(inDay / 60))}:${digits(inDay % 60)}`;
}

/** 4 h 30 min, or 45 min */
export function duration(value: number): string {
  const hours = Math.floor(value / 60);
  const rest = value % 60;
  if (!hours) {
    return `${rest} min`;
  }
  return `${hours} h${rest ? ` ${rest} min` : ""}`;
}

export function hours(shift: { starts_at: string; ends_at: string }): string {
  return `${hour(minutes(shift.starts_at))} – ${hour(minutes(shift.ends_at))}`;
}

const LONG = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
  timeZone: "UTC",
});
const SHORT = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" });

function noon(day: number): Date {
  return new Date((day * DAY + DAY / 2) * 60_000);
}

/** Saturday 12 June */
export function dayName(day: number): string {
  return LONG.format(noon(day));
}

/** Sat */
export function shortDay(day: number): string {
  return SHORT.format(noon(day));
}

/** The day of a real moment, such as the end of an event: 14 June 2027 */
export function date(moment: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date(moment));
}
