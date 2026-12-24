// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Change, Custom, Farm, Line, Plan } from "./client";

/** The changes that the page makes in a plan. Each one gives a new plan. */

/** An identifier for what the page adds. */
export function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(10));
  return Array.from(bytes, (byte) => (byte % 36).toString(36)).join("");
}

export function editFarm(plan: Plan, values: Partial<Farm>): Plan {
  return { ...plan, farm: { ...plan.farm, ...values } };
}

export function addLine(plan: Plan, line: Line): Plan {
  return { ...plan, lines: [...plan.lines, line] };
}

export function editLine(plan: Plan, id: string, values: Partial<Line>): Plan {
  return {
    ...plan,
    lines: plan.lines.map((line) => (line.id === id ? { ...line, ...values } : line)),
  };
}

export function correct(plan: Plan, id: string, values: Custom): Plan {
  const line = plan.lines.find((one) => one.id === id);
  return line ? editLine(plan, id, { custom: { ...line.custom, ...values } }) : plan;
}

/** Takes the vegetable away, and what happened to it. */
export function removeLine(plan: Plan, id: string): Plan {
  return {
    ...plan,
    lines: plan.lines.filter((line) => line.id !== id),
    changes: plan.changes.filter((change) => change.line !== id),
  };
}

export function removeChange(plan: Plan, id: string): Plan {
  return { ...plan, changes: plan.changes.filter((change) => change.id !== id) };
}

function sameSubject(one: Change, other: Change): boolean {
  return (
    one.kind !== "resow" &&
    other.kind === one.kind &&
    other.line === one.line &&
    other.rank === one.rank
  );
}

/** A planting is late once, lost once and placed once: the last word is the good one. */
export function putChange(plan: Plan, change: Change): Plan {
  const others = plan.changes.filter((one) => !sameSubject(change, one));
  return { ...plan, changes: [...others, change] };
}
