// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Planting, Result } from "./client";
import type { Names } from "./words";

/** What to do in a week, taken from what really happens on the beds. */
export interface Task {
  week: string;
  kind: "nursery" | "sow" | "plant" | "harvest";
  planting: Planting;
  quarters: number;
  beds: string[];
}

export const KINDS: Record<Task["kind"], string> = {
  nursery: "Sow in the nursery",
  sow: "Sow or set in place",
  plant: "Plant out",
  harvest: "Start to harvest",
};

/** The tasks of the season, in order. What is lost or impossible asks for nothing. */
export function tasksOf(result: Result, names: Names): Task[] {
  const tasks: Task[] = [];
  for (const planting of result.plantings) {
    const pieces = result.actual.filter(
      (one) => one.planting === planting.key && one.state !== "no_room" && one.state !== "too_late",
    );
    const add = (kind: Task["kind"], weekOf: (index: number) => string) => {
      const byWeek = new Map<string, Task>();
      pieces.forEach((piece, index) => {
        const week = weekOf(index);
        const task = byWeek.get(week) ?? { week, kind, planting, quarters: 0, beds: [] };
        task.quarters += piece.quarters.length;
        if (!task.beds.includes(piece.bed)) {
          task.beds.push(piece.bed);
        }
        byWeek.set(week, task);
      });
      tasks.push(...byWeek.values());
    };
    if (planting.sow !== planting.plant && pieces.length > 0) {
      // The young plants are sown all together, even when a part waits for its bed.
      const late = pieces.map((one) => one.wanted).sort()[0] ?? planting.plant;
      const week = shift(planting.sow, planting.plant, late);
      const quarters = pieces.reduce((sum, one) => sum + one.quarters.length, 0);
      tasks.push({ week, kind: "nursery", planting, quarters, beds: [] });
    }
    add(planting.sow === planting.plant ? "sow" : "plant", (index) => pieces[index]?.start ?? "");
    if (planting.lost < 100) {
      add("harvest", (index) => pieces[index]?.ready ?? "");
    }
  }
  const order = Object.keys(KINDS);
  return tasks.sort(
    (one, other) =>
      one.week.localeCompare(other.week) ||
      order.indexOf(one.kind) - order.indexOf(other.kind) ||
      names.line(one.planting.line).localeCompare(names.line(other.planting.line), "en"),
  );
}

function shift(week: string, from: string, to: string): string {
  const time = Date.parse(week) + Date.parse(to) - Date.parse(from);
  return new Date(time).toISOString().slice(0, 10);
}
