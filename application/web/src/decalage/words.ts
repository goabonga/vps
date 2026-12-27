// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** How the page writes the amounts, the dates and the hours. */

import type { FileProblem } from "./meter";
import type { Kind } from "./habit";
import type { Option } from "./tariff";

const euros = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const cents = new Intl.NumberFormat("en-GB", { style: "currency", currency: "EUR" });
const whole = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const percents = new Intl.NumberFormat("en-GB", { style: "percent", maximumFractionDigits: 1 });
const prices = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "EUR",
  minimumFractionDigits: 4,
});
const days = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });
const months = new Intl.DateTimeFormat("en-GB", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

export const euro = (value: number) => euros.format(value);
export const cent = (value: number) => cents.format(value);
export const count = (value: number) => whole.format(value);
export const percent = (value: number) => percents.format(value);
export const price = (value: number) => prices.format(value);
export const kwh = (wh: number) => `${whole.format(wh / 1000)} kWh`;
export const day = (date: string) => days.format(new Date(`${date}T00:00:00Z`));
export const month = (name: string) => months.format(new Date(`${name}-01T00:00:00Z`));

/** A difference that says its direction, and nothing when it rounds to zero. */
export function change(value: number): string {
  if (Math.abs(value) < 0.5) return euros.format(0);
  return `${value < 0 ? "−" : "+"}${euros.format(Math.abs(value))}`;
}

/** The hour of the clock, which is also the value of a field of the kind "time". */
export const clock = (minute: number) =>
  [Math.floor(minute / 60) % 24, minute % 60].map((one) => String(one).padStart(2, "0")).join(":");
export function duration(length: number): string {
  const [hours, minutes] = [Math.floor(length / 60), length % 60];
  return [hours && `${hours} h`, minutes && `${minutes} min`].filter(Boolean).join(" ") || "0 h";
}

/** A number typed with a point or with a comma, as French bills write it. */
export function numberIn(text: string): number {
  const value = text.trim().replace(",", ".");
  return /^\d+(\.\d*)?$|^\.\d+$/.test(value) ? Number(value) : NaN;
}

export function fromField(value: string): number | undefined {
  const found = /^(\d{2}):(\d{2})/.exec(value);
  return found ? Number(found[1]) * 60 + Number(found[2]) : undefined;
}

export const plural = (value: number, one: string, many = `${one}s`) =>
  `${count(value)} ${value > 1 ? many : one}`;

export const OPTION_NAMES: Record<Option, string> = {
  base: "Base",
  dual: "Heures creuses",
  tempo: "Tempo",
};

/** The contracts keep their French names, so that people find them on their bill. */
export const OPTION_MEANINGS: Record<Option, string> = {
  base: "one price at every hour",
  dual: "off-peak hours: cheaper 8 hours a day",
  tempo: "the price follows the colour of the day",
};

export const HABIT_NAMES: Record<Kind, string> = {
  water: "Water heater",
  car: "Car charging",
  washing: "Washing machine or dishwasher",
  other: "Other appliance",
};

export const PROBLEMS: Record<FileProblem, string> = {
  unreadable: "This workbook does not open. Is it complete?",
  unknown:
    "I do not recognise this table. I need a file of the load curve (columns Début, Fin, Valeur, or Horodate, Valeur) or of the daily energy (Date, Valeur en kWh).",
  production: "This is what your panels produce, not what you use.",
  unit: "The unit is not the one that I expect: kW or W for a load curve, kWh for the energy of a day.",
  step: "The measures are too far apart: I need at least one per hour.",
  empty: "There is no measure in this file.",
  too_large: "This file is too large (8 MB at most).",
  too_many: "There are too many files (120 at most at a time).",
  several_meters: "These files come from two different meters.",
};
