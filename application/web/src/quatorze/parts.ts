// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Ingredient, PartChange, Recipe, Whole } from "./types";

/** A part of a recipe that is being written. */
export interface Draft extends PartChange {
  key: string;
  label: string;
  kind: "ingredient" | "base" | "new";
}

/** A name without its case and its accents. The api has the last word on what is the same. */
export function fold(text: string): string {
  return text
    .toLowerCase()
    .replaceAll("œ", "oe")
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function ofIngredient(ingredient: Ingredient): Draft {
  return {
    key: ingredient.id,
    label: ingredient.name,
    kind: "ingredient",
    ingredient: ingredient.id,
  };
}

export function ofRecipe(recipe: Recipe): Draft {
  return { key: recipe.id, label: recipe.name, kind: "base", recipe: recipe.id };
}

export function ofName(name: string): Draft {
  return { key: `new/${fold(name)}`, label: name, kind: "new", name };
}

/** What a recipe may use: every ingredient, and the recipes except itself. */
export function choices(whole: Whole, self?: string): Draft[] {
  return [
    ...whole.recipes.filter((recipe) => recipe.id !== self).map(ofRecipe),
    ...whole.ingredients.map(ofIngredient),
  ];
}

/** "butter, flour" gives two parts: the ones that exist, or new ingredients. */
export function readParts(text: string, known: readonly Draft[]): Draft[] {
  return text
    .split(/[,;\n]/)
    .map((name) => name.trim())
    .filter((name) => /[\p{L}\p{N}]/u.test(name))
    .map((name) => known.find((choice) => fold(choice.label) === fold(name)) ?? ofName(name));
}

/** The parts with new ones, each one once. */
export function addParts(parts: readonly Draft[], more: readonly Draft[]): Draft[] {
  const all = new Map([...parts, ...more].map((part) => [part.key, part]));
  return [...all.values()];
}

/** What to send of a part. */
export function toChange(part: Draft): PartChange {
  if (part.ingredient) return { ingredient: part.ingredient };
  if (part.recipe) return { recipe: part.recipe };
  return { name: part.label };
}
