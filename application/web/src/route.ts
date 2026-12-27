// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The address of a screen is after the #: a browser never sends that part, neither to a server
 * nor in a Referer. It holds the secret of the plan.
 */
export type Tab = "promise" | "beds" | "season" | "assumptions" | "sheet";
export type Route =
  { screen: "home" } | { screen: "sources" } | { screen: "plan"; key: string; tab: Tab };

const KEY = /rebours_key_[A-Za-z0-9_-]{20,80}/;
export const TABS: Tab[] = ["promise", "beds", "season", "assumptions", "sheet"];

export function parse(hash: string): Route {
  const [root, key = "", tab = ""] = hash.replace(/^#?\/?/, "").split("/");
  if (root === "sources") {
    return { screen: "sources" };
  }
  if (root !== "p" || keyIn(key) !== key || !key) {
    return { screen: "home" };
  }
  return { screen: "plan", key, tab: TABS.find((one) => one === tab) ?? "promise" };
}

export function link(key: string, tab?: Tab): string {
  return ["#/p", key, ...(tab ? [tab] : [])].join("/");
}

/** The key of a link that somebody pastes, whole or not. */
export function keyIn(text: string): string {
  return KEY.exec(text)?.[0] ?? "";
}
