// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Field, Scalar } from "./client";

/** The names of an address: `*` alone is any item of a list. */
export function join(address: string, name: string): string {
  const escaped = name.replaceAll("~", "~0").replaceAll("/", "~1");
  return `${address}/${escaped === "*" ? "~2" : escaped}`;
}

export function nameOf(part: string): string {
  return part.replaceAll("~2", "*").replaceAll("~1", "/").replaceAll("~0", "~");
}

export interface Node {
  address: string;
  /** As a developer writes it: `lines[]`. */
  name: string;
  type: string;
  required: boolean;
  values: Scalar[];
  children: Node[];
}

const PLACES: Record<string, string> = {
  query: "Parameters",
  header: "Headers",
  cookie: "Cookies",
  body: "Body",
};

export const placeName = (root: string) => PLACES[root] ?? `Answer ${root}`;

/** The fields as a tree. The items of a list are shown on the line of the list. */
export function treeOf(fields: Field[]): Node[] {
  const known = new Map<string, Node>();
  const roots: Node[] = [];
  for (const field of fields) {
    const cut = field.address.lastIndexOf("/");
    const parent = cut < 0 ? undefined : known.get(field.address.slice(0, cut));
    const last = field.address.slice(cut + 1);
    if (parent && last === "*") {
      // What is under the items hangs from the list itself.
      parent.name += "[]";
      if (!parent.values.length) parent.values = field.values ?? [];
      known.set(field.address, parent);
      continue;
    }
    const node: Node = {
      address: field.address,
      name: cut < 0 ? field.address : nameOf(last),
      type: field.type,
      required: field.required,
      values: field.values ?? [],
      children: [],
    };
    known.set(field.address, node);
    if (parent) {
      parent.children.push(node);
    } else if (cut < 0) {
      roots.push(node);
    } else {
      // The places of the parameters are not fields: they come with their first parameter.
      const place = field.address.slice(0, cut);
      const root: Node = {
        address: place,
        name: place,
        type: "",
        required: true,
        values: [],
        children: [node],
      };
      known.set(place, root);
      roots.push(root);
    }
  }
  return roots;
}

/** Whether a field is used because an object that holds it is used as a whole. */
export function heldBy(used: ReadonlySet<string>, address: string): boolean {
  let parent = address;
  while (parent.includes("/")) {
    parent = parent.slice(0, parent.lastIndexOf("/"));
    if (used.has(parent)) return true;
  }
  return false;
}

/** Uses a field or not. A whole object replaces the fields that were chosen in it. */
export function toggle(used: ReadonlySet<string>, address: string): Set<string> {
  if (used.has(address)) {
    return new Set([...used].filter((one) => one !== address));
  }
  return new Set([...[...used].filter((one) => !one.startsWith(`${address}/`)), address]);
}
