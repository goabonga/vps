// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The 14 allergens in the order of the regulation, with the kinds that it names. */
export const FAMILIES: readonly { code: string; kinds: readonly string[] }[] = [
  { code: "gluten", kinds: ["wheat", "rye", "barley", "oats"] },
  { code: "crustaceans", kinds: [] },
  { code: "eggs", kinds: [] },
  { code: "fish", kinds: [] },
  { code: "peanuts", kinds: [] },
  { code: "soybeans", kinds: [] },
  { code: "milk", kinds: [] },
  {
    code: "nuts",
    kinds: ["almond", "hazelnut", "walnut", "cashew", "pecan", "brazil", "pistachio", "macadamia"],
  },
  { code: "celery", kinds: [] },
  { code: "mustard", kinds: [] },
  { code: "sesame", kinds: [] },
  { code: "sulphites", kinds: [] },
  { code: "lupin", kinds: [] },
  { code: "molluscs", kinds: [] },
];

/** As the annex II of the regulation (EU) 1169/2011 writes them. */
const NAMES: Record<string, string> = {
  gluten: "Cereals containing gluten",
  crustaceans: "Crustaceans",
  eggs: "Eggs",
  fish: "Fish",
  peanuts: "Peanuts",
  soybeans: "Soybeans",
  milk: "Milk",
  nuts: "Nuts",
  celery: "Celery",
  mustard: "Mustard",
  sesame: "Sesame seeds",
  sulphites: "Sulphur dioxide and sulphites",
  lupin: "Lupin",
  molluscs: "Molluscs",
  wheat: "wheat",
  rye: "rye",
  barley: "barley",
  oats: "oats",
  almond: "almonds",
  hazelnut: "hazelnuts",
  walnut: "walnuts",
  cashew: "cashews",
  pecan: "pecan nuts",
  brazil: "Brazil nuts",
  pistachio: "pistachio nuts",
  macadamia: "macadamia or Queensland nuts",
};

const UNSPECIFIED: Record<string, string> = {
  gluten: "cereal not specified",
  nuts: "not specified",
};

/** The name of an allergen or of a kind. A code that the page does not know is shown as it
 * is: it must never disappear. */
export function nameOf(code: string): string {
  return NAMES[code] ?? code;
}

export function familyOf(code: string): string {
  return code.split(":")[0] ?? code;
}

/** What is known of one of the 14 in these codes: its kinds, and "not specified" when a code
 * has none. */
export function kindsOf(codes: readonly string[], family: string): string[] {
  const kinds = codes.filter((code) => code.startsWith(`${family}:`));
  const names = kinds.map((code) => nameOf(code.slice(family.length + 1)));
  const unspecified = UNSPECIFIED[family];
  return codes.includes(family) && unspecified ? [...names, unspecified] : names;
}

const ORDER = FAMILIES.map(({ code }) => code);

/** "cereals containing gluten (wheat), milk": the names in full, in the order of the regulation. */
export function describe(codes: readonly string[]): string {
  const families = [...new Set(codes.map(familyOf))];
  return families
    .sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b))
    .map((family) => {
      const kinds = kindsOf(codes, family);
      const name = nameOf(family).toLowerCase();
      return kinds.length ? `${name} (${kinds.join(", ")})` : name;
    })
    .join(", ");
}
