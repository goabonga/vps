// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The address of a screen is after the #: a browser never sends that part, neither to a server
 * nor in a Referer. It holds the key of the shed, or the secret of the code of a crate.
 */
export type Route =
  | { screen: "home" }
  | { screen: "crate"; tag: string }
  | { screen: "lend" | "today" | "stock" | "labels"; key: string }
  | { screen: "loan"; key: string; loan: string };

const KEY = /remise_key_[A-Za-z0-9_-]{20,80}/;
const TAG = /^remise_crate_[A-Za-z0-9_-]{20,80}$/;
const ID = /^[0-9a-f-]{36}$/;

const WORDS = {
  lend: "lend",
  today: "today",
  stock: "equipment",
  labels: "labels",
} as const;

export function parse(hash: string): Route {
  const [root, secret = "", word = "", id = ""] = hash.replace(/^#?\/?/, "").split("/");
  if (root === "c" && TAG.test(secret)) {
    return { screen: "crate", tag: secret };
  }
  if (root !== "r" || keyIn(secret) !== secret || !secret) {
    return { screen: "home" };
  }
  if (word === "loan" && ID.test(id)) {
    return { screen: "loan", key: secret, loan: id };
  }
  for (const screen of ["lend", "stock", "labels"] as const) {
    if (WORDS[screen] === word) {
      return { screen, key: secret };
    }
  }
  return { screen: "today", key: secret };
}

export function link(key: string, screen: keyof typeof WORDS): string {
  return `#/r/${key}/${WORDS[screen]}`;
}

export function loanLink(key: string, loan: string): string {
  return `#/r/${key}/loan/${loan}`;
}

export function crateLink(tag: string): string {
  return `#/c/${tag}`;
}

/** The key of a link that somebody pastes, whole or not. */
export function keyIn(text: string): string {
  return KEY.exec(text)?.[0] ?? "";
}
