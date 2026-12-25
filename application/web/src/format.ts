// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Offer, Period, Solution, Version } from "./api";

/** 1900 cents: "€19"; 1583: "€15.83". */
export function money(amount: number, currency: string): string {
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: currency.toUpperCase(),
    minimumFractionDigits: amount % 100 ? 2 : 0,
  }).format(amount / 100);
}

export function amountOf(offer: Offer, period: Period): number {
  return period === "month" ? offer.month : offer.year;
}

export function perPeriod(offer: Offer, period: Period): string {
  const unit = period === "month" ? "month" : "year";
  return `${money(amountOf(offer, period), offer.currency)} per ${unit}`;
}

/** What a year costs less than twelve months. */
export function saving(offer: Offer): number {
  return 12 * offer.month - offer.year;
}

export function day(iso: string): string {
  const options = { day: "numeric", month: "long", year: "numeric" } as const;
  return new Date(iso).toLocaleDateString("en-GB", { ...options, timeZone: "Europe/Paris" });
}

export function size(bytes: number): string {
  const units = { maximumFractionDigits: 1 };
  return bytes < 1_000_000
    ? `${Math.max(1, Math.round(bytes / 1000)).toLocaleString("en-GB")} kB`
    : `${(bytes / 1_000_000).toLocaleString("en-GB", units)} MB`;
}

/** Positive when `a` is after `b`: 1.10.0 is after 1.9.0. */
export function compare(a: string, b: string): number {
  const [left, right] = [a, b].map((number) => number.split(".").map(Number));
  const index = left.findIndex((part, at) => part !== right[at]);
  return index < 0 ? 0 : left[index] - right[index];
}

/** The versions that came after the last one that was downloaded, or all when none was. */
export function newer(solution: Solution, downloads: { slug: string; number: string }[]) {
  const mine = downloads
    .filter((one) => one.slug === solution.slug)
    .map((one) => one.number)
    .sort(compare);
  const have = mine.at(-1);
  const versions: Version[] = have
    ? solution.versions.filter((version) => compare(version.number, have) > 0)
    : solution.versions;
  return { have, versions };
}
