// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Cause, CropId, Planting, Result, Source } from "./client";
import { named } from "./weeks";

/** The name of each vegetable in the plural, two letters for the small spaces, and its hue. */
export const CROPS: Record<CropId, { name: string; code: string; hue: number }> = {
  aubergine: { name: "Aubergines", code: "Au", hue: 315 },
  bean: { name: "Green beans", code: "Gb", hue: 135 },
  beetroot: { name: "Beetroots", code: "Be", hue: 350 },
  cabbage: { name: "Cabbages", code: "Cb", hue: 165 },
  carrot: { name: "Carrots", code: "Ca", hue: 55 },
  cauliflower: { name: "Cauliflowers", code: "Cf", hue: 100 },
  celeriac: { name: "Celeriacs", code: "Ce", hue: 80 },
  chard: { name: "Chard", code: "Ch", hue: 10 },
  courgette: { name: "Courgettes", code: "Co", hue: 150 },
  cucumber: { name: "Cucumbers", code: "Cu", hue: 180 },
  kale: { name: "Kale", code: "Ka", hue: 195 },
  leek: { name: "Leeks", code: "Le", hue: 210 },
  lettuce: { name: "Lettuces", code: "Lt", hue: 120 },
  onion: { name: "Onions", code: "On", hue: 290 },
  pepper: { name: "Peppers", code: "Pe", hue: 40 },
  potato: { name: "Potatoes", code: "Po", hue: 90 },
  radish: { name: "Radishes", code: "Ra", hue: 0 },
  squash: { name: "Squashes", code: "Sq", hue: 65 },
  tomato: { name: "Tomatoes", code: "To", hue: 25 },
  turnip: { name: "Turnips", code: "Tu", hue: 260 },
};

export function nameOf(crop: CropId): string {
  return CROPS[crop]?.name ?? crop;
}

export const SOURCES: Record<Source, string> = {
  eurostat: "Eurostat",
  handbook: "USDA 1967",
  bulletin: "USDA 1985",
  guess: "no source",
  grower: "corrected by you",
};

export const ERRORS: Record<string, string> = {
  network: "The server does not answer. Check your connection.",
  unavailable: "The server is busy. Try again in a moment.",
  unknown_link: "This link opens no plan: it is incomplete, or the plan was deleted.",
  too_many_requests: "Too many requests at once. Wait a little.",
  changed: "This plan was changed in another page.",
  invalid: "A value is not accepted.",
  promise_too_large: "This promise asks for far too many beds: a number is probably wrong.",
  too_large: "This plan is too long.",
  unknown: "Something went wrong.",
};

const number = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 });

export function kilos(grams: number): string {
  return grams < 1000
    ? `${number.format(Math.round(grams))} g`
    : `${new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 }).format(grams / 1000)} kg`;
}

/** Quarters of bed, as beds: "2.25 beds". */
export function beds(quarters: number): string {
  return `${number.format(quarters / 4)} ${quarters > 4 ? "beds" : "bed"}`;
}

export function metres(quarters: number, length: number): string {
  return `${number.format((quarters * length) / 4)} m`;
}

export function count(value: number, one: string, many: string): string {
  return `${number.format(value)} ${value > 1 ? many : one}`;
}

/** "Carrots no. 2", or "Carrots, resown 1". */
export function plantingName(crop: CropId, planting: Pick<Planting, "rank">): string {
  const rank = String(planting.rank);
  return rank.startsWith("s")
    ? `${nameOf(crop)}, resown ${rank.slice(1)}`
    : `${nameOf(crop)} no. ${rank}`;
}

/** Finds the names in a result. */
export class Names {
  private readonly crops: Map<string, CropId>;
  private readonly plantings: Map<string, Planting>;

  constructor(lines: { id: string; crop: CropId }[], result: Result) {
    this.crops = new Map(lines.map((line) => [line.id, line.crop]));
    this.plantings = new Map(result.plantings.map((one) => [one.key, one]));
  }

  crop(line: string): CropId {
    return this.crops.get(line) ?? "";
  }

  line(line: string): string {
    return nameOf(this.crop(line));
  }

  planting(key: string): string {
    const planting = this.plantings.get(key);
    return planting ? plantingName(this.crop(planting.line), planting) : key;
  }
}

/** Why a vegetable is missing, in a sentence that can be read alone. */
export function reason(cause: Cause, names: Names): string {
  const planting = names.planting(cause.planting ?? "");
  switch (cause.kind) {
    case "early":
      return `Too early: even planted on the first safe date, nothing is ready before ${named(cause.nearest ?? "")}.`;
    case "season":
      return `Too late: the last safe planting only lasts until ${named(cause.nearest ?? "")}.`;
    case "late":
      return `${planting}: sown late.`;
    case "lost":
      return `${planting}: crop lost.`;
    case "bed":
      return `${planting}: the bed is still taken by ${names.planting(cause.by ?? "")}.`;
    case "too_late":
      return `${planting}: a part is not planted, the last safe date is over.`;
    case "room":
      return `${planting}: there are not enough beds, even empty ones.`;
  }
}

export const STATES = {
  full: { mark: "●", word: "full", long: "all that is promised is there" },
  short: { mark: "◐", word: "incomplete", long: "a promised vegetable is missing" },
  thin: { mark: "○", word: "thin", long: "fewer vegetables than your minimum" },
};
