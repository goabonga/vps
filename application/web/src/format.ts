// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Offer, Period, Plan } from "./api";

/** 1900 cents: "€19"; 1583: "€15.83". */
export function money(amount: number, currency: string): string {
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: currency.toUpperCase(),
    minimumFractionDigits: amount % 100 ? 2 : 0,
  }).format(amount / 100);
}

export function perPeriod(offer: Offer, plan: Plan, period: Period): string {
  return `${money(plan[period], offer.currency)} per ${period}`;
}

/** What a year costs less than twelve months. */
export function saving(plan: Plan): number {
  return 12 * plan.month - plan.year;
}

export function day(iso: string): string {
  const options = { day: "numeric", month: "long", year: "numeric" } as const;
  return new Date(iso).toLocaleDateString("en-GB", { ...options, timeZone: "Europe/Paris" });
}

export function moment(iso: string): string {
  const options = { dateStyle: "medium", timeStyle: "short" } as const;
  return new Date(iso).toLocaleString("en-GB", { ...options, timeZone: "Europe/Paris" });
}

export function credits(amount: number): string {
  return amount.toLocaleString("en-GB", { maximumFractionDigits: 3 });
}

export function seconds(ms: number): string {
  return `${(ms / 1000).toLocaleString("en-GB", { maximumFractionDigits: 1 })} s`;
}
