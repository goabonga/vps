// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api answers: see application/api/src/vps_api/quatorze/schemas.py. */

export type State = "to_check" | "to_review" | "ready";

export interface Suggestion {
  contains: string[];
  read_label: boolean;
}

export interface CatalogueEntry extends Suggestion {
  name: string;
}

export interface Ingredient {
  id: string;
  name: string;
  supplier: string;
  contains: string[];
  traces: string[];
  confirmed_at: string | null;
  suggestion: Suggestion | null;
}

/** For each allergen, the ingredients that bring it. */
export type Origins = Record<string, string[]>;

export interface Recipe {
  id: string;
  name: string;
  dish: boolean;
  parts: { ingredient: string | null; recipe: string | null }[];
  own_traces: string[];
  contains: Origins;
  traces: Origins;
  state: State;
  unconfirmed: string[];
  empty: string[];
  review_causes: string[];
}

export interface Change {
  name: string;
  kind: "new" | "changed" | "gone";
  added?: string[];
  removed?: string[];
}

export interface SheetInfo {
  number: number;
  published_at: string;
}

export interface MenuDish {
  recipe: string;
  section: string;
}

export interface Menu {
  id: string;
  code: string;
  name: string;
  event_date: string | null;
  dishes: MenuDish[];
  digest: string;
  current: boolean;
  changes: Change[];
  sheets: SheetInfo[];
}

export interface Whole {
  kitchen: { name: string; example: boolean; expires_on: string };
  ingredients: Ingredient[];
  recipes: Recipe[];
  menus: Menu[];
}

export interface SheetDish {
  id: string;
  section: string;
  name: string;
  contains: Origins;
  traces: Origins;
}

export interface Sheet extends SheetInfo {
  replaced_at: string | null;
  content: { kitchen: string; menu: string; event_date: string | null; dishes: SheetDish[] };
}

export interface PublicDish {
  section: string;
  name: string;
  contains: string[];
  traces: string[];
  checking: boolean;
}

export interface PublicSheet extends SheetInfo {
  kitchen: string;
  menu: string;
  event_date: string | null;
  example: boolean;
  dishes: PublicDish[];
}

export interface IngredientChange {
  name: string;
  supplier: string;
  contains: string[];
  traces: string[];
  confirmed: boolean;
  acknowledged?: boolean;
}

/** One of the three. */
export interface PartChange {
  ingredient?: string;
  recipe?: string;
  name?: string;
}

export interface RecipeChange {
  name: string;
  dish: boolean;
  traces: string[];
  parts: PartChange[];
}

export interface MenuChange {
  name: string;
  event_date: string | null;
}
