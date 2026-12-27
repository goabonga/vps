// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import type { Episode, Point, Reading, Sheet, Substance } from "./client";

const LONG = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });
const SHORT = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });
const DAY = 24 * 3600 * 1000;

export function longDay(day: string): string {
  return LONG.format(new Date(day));
}

export function shortDay(day: string): string {
  return SHORT.format(new Date(day));
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString("en-GB")} ${count === 1 ? one : many}`;
}

export function daysSince(day: string, now = Date.now()): number {
  return Math.max(0, Math.floor((now - new Date(day).getTime()) / DAY));
}

/** "55 days ago", "6 months ago". */
export function age(day: string, now = Date.now()): string {
  const days = daysSince(day, now);
  if (days < 1) return "today";
  if (days < 90) return `${plural(days, "day")} ago`;
  if (days < 730) return `${Math.floor(days / 30.4)} months ago`;
  return `${Math.floor(days / 365.25)} years ago`;
}

interface Known {
  name: string;
  what: string;
}

/** What people ask about, in the words that they use. No advice: only what it is. */
export const WATCHED: Record<string, Known> = {
  ecoli: { name: "Escherichia coli", what: "bacteria that point to faecal contamination" },
  enterococci: { name: "Enterococci", what: "bacteria that point to faecal contamination" },
  nitrates: { name: "Nitrates", what: "fertiliser, livestock, waste water" },
  pesticides: { name: "Total pesticides", what: "sum of the ones that were looked for" },
  pfas: { name: "PFAS, sum of 20", what: "“forever chemicals”" },
  lead: { name: "Lead", what: "mostly from the pipes of the building" },
  vinyl_chloride: { name: "Vinyl chloride", what: "some old PVC pipes" },
  arsenic: { name: "Arsenic", what: "often natural, from the rocks" },
  trihalomethanes: { name: "Trihalomethanes", what: "by-products of chlorine" },
  bromates: { name: "Bromate", what: "by-product of ozone and chlorine" },
  perchlorate: { name: "Perchlorate", what: "old fertiliser, explosives" },
  tfa: { name: "TFA", what: "small PFAS, not in the sum of 20" },
};

/** What a conclusion is about, as the api found it by its words. */
export const MENTIONS: Record<string, string> = {
  infants: "infants",
  pregnancy: "pregnant women",
  vulnerable: "vulnerable people",
  bottled: "bottled water",
  boiling: "boiling the water",
  advice: "advice to users",
  restriction: "a restriction",
  ban: "not using the water",
  food: "use for food",
};

export function nameOf(substance: Substance): string {
  return substance.english || substance.name;
}

/** The numbers are published with a decimal comma. */
function point(text: string): string {
  return text.replace(/(\d),(?=\d)/g, "$1.").replace(/,$/, "");
}

/** "n/(100mL)" is a count in 100 mL. */
export function withUnit(text: string, unit: string): string {
  const read = unit
    .replace(/^(?:n|NPP)\/\(?(\d+) ?mL\)?$/i, "per $1 mL")
    .replace(/^(?:n|NPP)\/\(?(\d+) ?L\)?$/i, "per $1 L")
    .replace(/^n\/mL$/, "per mL")
    .replace(/^n\((?:cellules)\)\/mL$/, "cells per mL")
    .replace(/^UFC\/L$/, "colonies per L")
    .replace(/^°f$/, "French degrees")
    .replace(/^mSv\/a$/, "mSv a year")
    // Units of the source that mean "pH unit" and "does not apply".
    .replace(/^(?:unité pH|SANS OBJET)$/, "");
  return read ? `${text} ${read}` : text;
}

/** A threshold, whose unit is at the end. */
export function threshold(text: string): string {
  const [, value, unit] = /^(-?[\d.]+(?: to -?[\d.]+)?)\s*(.*)$/.exec(text) ?? [];
  return value ? withUnit(value, unit ?? "") : text;
}

/** The usual results in words of the laboratories. */
const WORDED: Record<string, string> = {
  "aspect normal": "normal",
  "aspect anormal": "abnormal",
  "aucun changement anormal": "no abnormal change",
  "changement anormal": "abnormal change",
  "a l'équilibre": "balanced water",
  "eau agressive": "corrosive water",
  "légèrement agressive": "slightly corrosive water",
  "eau incrustante": "scaling water",
  "légèrement incrustante": "slightly scaling water",
  oui: "yes",
  non: "no",
};

/** The result of a laboratory, in words when it is not a plain number. */
export function resultOf(reading: Pick<Reading, "text" | "kind">, unit: string): string {
  const { text, kind } = reading;
  if (kind === "missing") return "not measured";
  if (kind === "text") return WORDED[text.trim().toLowerCase()] ?? "a result in words";
  if (kind === "found") return text === "TRACES" ? "traces" : "present";
  if (kind === "absent") return "absent";
  if (kind === "over" && !/\d/.test(text)) return "too many to count";
  if (kind === "below" && !/\d/.test(text)) return "below an unpublished threshold";
  return withUnit(point(text).replace(/^<\s*/, "less than ").replace(/^>\s*/, "more than "), unit);
}

function share(point: Point): string {
  return point.share.replace(/\s*%/, "%");
}

/** Where a sample was taken. */
export function placeOf(points: Point[], id: string): string {
  const point = points.find((one) => one.id === id);
  if (!id || !point) return "in the network";
  const part = point.share ? `, which gives ${share(point)} of the water of the network` : "";
  return `upstream, at “${point.name}”${part}`;
}

/** The same in a few words, where the whole sentence was already said. */
export function shortPlace(points: Point[], id: string): string {
  const point = points.find((one) => one.id === id);
  if (!id || !point) return "in the network";
  return `upstream, ${point.name}${point.share && ` (${share(point)} of the water)`}`;
}

/** Since when a substance is out of a threshold, and how sure this is. */
export function story(episode: Episode, unit: string, sheet: Pick<Sheet, "searched_from">): string {
  const rule = episode.threshold;
  const out = rule === "limit" ? "Above the limit" : "Outside the reference";
  const worst = resultOf(
    { text: episode.worst, kind: /\d/.test(episode.worst) ? "value" : "text" },
    unit,
  );
  const before = episode.before
    ? `The result before, of ${longDay(episode.before)}, was within the ${rule}.`
    : `No older result tells when it started (searched since ${longDay(sheet.searched_from)}).`;
  const elsewhere = episode.point ? "" : ", maybe at another tap";
  const end = episode.back
    ? `First result within the ${rule} again: ${longDay(episode.back)}${elsewhere}.`
    : `No result published since shows a return ${rule === "limit" ? "below the limit" : "to the reference"}.`;
  if (episode.count === 1) {
    return `${out} on ${longDay(episode.first)} (${worst}). ${before} ${end}`;
  }
  const since = episode.back
    ? `from ${longDay(episode.first)} to ${longDay(episode.last)}`
    : `since ${longDay(episode.first)}`;
  return `${out} ${since}: ${episode.count} results, the furthest at ${worst}. ${before} ${end}`;
}

export interface Exceeded {
  substance: Substance;
  episode: Episode;
}

/** What went out of a threshold in the period of the sheet, the open ones first. */
export function exceeded(sheet: Sheet, kind: Episode["threshold"]): Exceeded[] {
  return sheet.substances
    .flatMap((substance) => substance.episodes.map((episode) => ({ substance, episode })))
    .filter(({ episode }) => episode.threshold === kind && episode.last >= sheet.first)
    .sort(
      (a, b) =>
        Number(a.episode.back !== null) - Number(b.episode.back !== null) ||
        b.episode.last.localeCompare(a.episode.last),
    );
}

export interface Headline {
  tone: "over" | "past" | "quiet";
  title: string;
  detail: string;
}

/** The first sentence of a sheet. It never says that the water is good: only what is published. */
export function headline(sheet: Sheet): Headline {
  const limits = exceeded(sheet, "limit");
  const open = new Set(
    limits.filter(({ episode }) => !episode.back).map(({ substance }) => substance.code),
  );
  const period = `${plural(sheet.samples, "sample")} published between ${longDay(sheet.first)} and ${longDay(sheet.last)}`;
  const outside = `Of ${period}, ${sheet.outside_limits} did not meet every limit.`;
  if (open.size) {
    return {
      tone: "over",
      title: `${plural(open.size, "substance")} above a quality limit in the last published result`,
      detail: outside,
    };
  }
  if (limits.length || sheet.outside_limits) {
    return {
      tone: "past",
      title: limits.length
        ? "A quality limit was exceeded, then met again"
        : "At least one sample did not meet the quality limits",
      detail: outside,
    };
  }
  return {
    tone: "quiet",
    title: "No limit exceeded in the published results",
    detail: `In ${period}. This says nothing of what was not looked for.`,
  };
}

const ORDER = { above: 3, undecided: 2, within: 1, none: 0 };

/** The last result of each point is kept apart: this is the one that weighs the most. */
export function heaviest(readings: Reading[]): Reading | undefined {
  const size = (reading: Reading) => {
    const number = Number.parseFloat(reading.text.replace(/^[<>]\s*/, "").replace(",", "."));
    // Less than 5 is not more than a measured 4.
    return Number.isNaN(number) ? -1 : reading.kind === "below" ? number / 1e6 : number;
  };
  return readings
    .filter((reading) => reading.kind !== "missing")
    .sort((a, b) => ORDER[b.limit] - ORDER[a.limit] || size(b) - size(a))[0];
}

export function numberOf(text: string): number | null {
  const number = Number.parseFloat(text.replace(/^[<>]\s*/, "").replace(",", "."));
  return Number.isNaN(number) ? null : number;
}
