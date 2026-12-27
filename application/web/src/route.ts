// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The address of a screen is after the #: a browser never sends that part, neither to a
 * server nor in a Referer. It holds the secret of the building.
 */
const SCREENS = {
  today: "",
  timeline: "timeline",
  entry: "entry",
  expenses: "expenses",
  expense: "expense",
  year: "year",
  shares: "lots",
  handover: "handover",
} as const;
export type Screen = keyof typeof SCREENS;

export type Route = { screen: "home" } | { screen: Screen; secret: string; id: string };

const SECRET = /mc_(?:edit|read)_[A-Za-z0-9_-]{43}/;
const ID = /^(?:[0-9a-f-]{36}|\d{4})$/;

export function parse(hash: string): Route {
  const [root, secret = "", word = "", id = ""] = hash.replace(/^#?\/?/, "").split("/");
  if (root !== "b" || secretIn(secret) !== secret || !secret) {
    return { screen: "home" };
  }
  const found = Object.entries(SCREENS).find(([, value]) => value === word);
  const screen = (found?.[0] ?? "today") as Screen;
  return { screen, secret, id: ID.test(id) ? id : "" };
}

export function link(secret: string, screen: Screen = "today", id = ""): string {
  return ["#/b", secret, SCREENS[screen], id].filter(Boolean).join("/");
}

/** The whole address, to keep or to send. */
export function address(secret: string): string {
  return `${window.location.origin}${window.location.pathname}${link(secret)}`;
}

/** The secret of a link that somebody pastes, whole or not. */
export function secretIn(text: string): string {
  return SECRET.exec(text)?.[0] ?? "";
}
