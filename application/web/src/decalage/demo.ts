// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * An invented house, to try the page in one click: 9 kVA, a heat pump, an electric car, a water
 * heater whose switch was never set. It writes the same files as a meter, that the page then reads
 * as any other.
 */

import type { Habit } from "./habit";
import { MINUTE, addDays, dayBounds, wallAt, weekday } from "./time";

export const FIRST = "2025-12-01";
export const LAST = "2026-11-30";

export const DEMO_HABITS: Habit[] = [
  { id: 1, kind: "water", kwh: 5, minutes: 150, from: 17 * 60, to: 22.5 * 60, perWeek: 7 },
  { id: 2, kind: "car", kwh: 11, minutes: 180, from: 18.5 * 60, to: 60, perWeek: 4 },
  { id: 3, kind: "washing", kwh: 1.2, minutes: 60, from: 20 * 60, to: 22 * 60, perWeek: 4 },
];

/** Numbers that look random, and are the same for everybody (mulberry32). */
function dice(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4_294_967_296;
  };
}

interface HalfHour {
  start: number;
  /** The average power in kW, or null when the meter was silent. */
  kw: number | null;
}

/** A use that starts at a time and lasts a while, at a constant power. */
interface Run {
  from: number;
  to: number;
  kw: number;
}

function dayOf(date: string, random: () => number): HalfHour[] {
  const month = Number(date.slice(5, 7));
  const weekend = weekday(date) >= 5;
  const away = date >= "2026-08-03" && date <= "2026-08-16";
  // From 0 in summer to 1 in January.
  const season = (Date.parse(date) - Date.parse("2026-01-20")) / (365.25 * 86_400_000);
  const cold = Math.max(0, Math.cos(2 * Math.PI * season)) * (0.7 + 0.6 * random());
  const runs: Run[] = [];
  const run = (start: number, minutes: number, kw: number, spread: number) => {
    const from = 30 * Math.round((start + (random() - 0.5) * spread) / 30);
    runs.push({ from, to: from + minutes, kw });
  };
  if (!away) {
    run(17 * 60, 150, 2, 60);
    if ([0, 2, 4, 5].includes(weekday(date))) run(18.5 * 60, 180, 11 / 3, 90);
    if ([1, 3, 5, 6].includes(weekday(date))) run(20 * 60, 60, 1.2, 60);
    run(weekend ? 9 * 60 : 7 * 60, 60, 0.6, 60);
    if (weekend) run(12.5 * 60, 60, 1.4, 60);
    run(19.5 * 60, 60, 1.1, 60);
  }

  const [start, end] = dayBounds(date);
  const halfHours: HalfHour[] = [];
  for (let at = start; at < end; at += 30 * MINUTE) {
    const { minute } = wallAt(at);
    let kw = 0.09 + 0.06 * random();
    if (!away) {
      const awake = minute >= 6.5 * 60 && minute < 23 * 60;
      const home = weekend || minute < 8.5 * 60 || minute >= 17.5 * 60;
      if (awake && home) kw += 0.12 + 0.15 * random();
      if (minute >= 18 * 60 && minute < 23 * 60) kw += month >= 10 || month <= 3 ? 0.25 : 0.12;
      kw += cold * (awake ? 0.95 : 0.55) * (0.8 + 0.4 * random());
    }
    for (const one of runs) if (minute >= one.from && minute < one.to) kw += one.kw;
    const silent = date === "2026-02-11" || (date === "2026-06-18" && minute < 600);
    halfHours.push({
      start: at,
      kw: silent || random() < 0.001 ? null : Math.round(kw * 1000) / 1000,
    });
  }
  return halfHours;
}

const two = (value: number) => String(value).padStart(2, "0");
const french = (date: string) => date.split("-").reverse().join("/");
const stamp = (instant: number) => {
  const { date, minute } = wallAt(instant);
  return `${french(date)} ${two(Math.floor(minute / 60))}:${two(minute % 60)}:00`;
};
const comma = (value: number) => String(value).replace(".", ",");

export interface DemoFile {
  name: string;
  text: string;
}

/** The whole year in one curve, or the five files that are quick to download. */
export function demoFiles(kind: "year" | "five"): DemoFile[] {
  const random = dice(2026);
  const days: [string, HalfHour[]][] = [];
  for (let date = FIRST; date <= LAST; date = addDays(date, 1)) {
    days.push([date, dayOf(date, random)]);
  }
  const curve = (name: string, first: string, last: string): DemoFile => {
    const lines = days
      .filter(([date]) => date >= first && date <= last)
      .flatMap(([, halfHours]) => halfHours)
      .map(({ start, kw }) =>
        [stamp(start), stamp(start + 30 * MINUTE), kw === null ? "NA" : comma(kw)].join(";"),
      );
    return { name, text: ["Début;Fin;Valeur (en kW)", ...lines].join("\n") };
  };
  if (kind === "year") return [curve("load-curve-example.csv", FIRST, LAST)];

  const totals = days.map(([date, halfHours]) => {
    // The meter knows its index: the energy of a day is right even without its half-hours.
    const kwh = halfHours.reduce((sum, { kw }) => sum + (kw ?? 0.4) / 2, 0);
    return `${french(date)};${comma(Math.round(kwh * 100) / 100)}`;
  });
  const weeks = ["2026-01-12", "2026-04-13", "2026-07-06", "2026-10-05"];
  return [
    {
      name: "daily-energy-example.csv",
      text: ["Date;Valeur (en kWh)", ...totals].join("\n"),
    },
    ...weeks.map((monday, index) =>
      curve(`week-${index + 1}-example.csv`, monday, addDays(monday, 6)),
    ),
  ];
}
