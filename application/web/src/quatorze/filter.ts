// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { familyOf } from "./allergens";
import type { PublicDish } from "./types";

export type Group = "contains" | "checking" | "traces" | "none";

/** Where a dish goes for someone who chose allergens. The first that applies: a dish is never
 * among the ones that do not declare them while something about it is not sure. */
export function groupOf(dish: PublicDish, chosen: ReadonlySet<string>): Group {
  if (dish.contains.some((code) => chosen.has(familyOf(code)))) return "contains";
  if (dish.checking) return "checking";
  if (dish.traces.some((code) => chosen.has(familyOf(code)))) return "traces";
  return "none";
}
