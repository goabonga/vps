// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Content } from "./client";

export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString("en-GB")} ${count === 1 ? one : many}`;
}

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function headline(content: Content): string {
  const { breaks, check } = content.counts;
  if (breaks) {
    return breaks > 1 ? `${breaks} changes break your code` : "One change breaks your code";
  }
  if (check) {
    return check > 1
      ? `Nothing breaks, ${check} points to check`
      : "Nothing breaks, one point to check";
  }
  if (content.verdict === "same") return "Nothing has changed";
  return "Nothing breaks for you";
}
