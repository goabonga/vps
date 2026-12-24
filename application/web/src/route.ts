// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The address of a screen is after the #: a browser never sends that part, neither to a
 * server nor in a Referer. It holds the secret of the space.
 */
export type Route =
  | { screen: "home" }
  | { screen: "sources" }
  | { screen: "space"; key: string }
  | { screen: "send"; key: string; product: string }
  | { screen: "product"; key: string; product: string }
  | { screen: "version"; key: string; version: string }
  | { screen: "report"; key: string; version: string };

const KEY = /^sillage_key_[A-Za-z0-9_-]{20,80}$/;
const ID = /^[0-9a-f-]{36}$/;

export function isKey(text: string): boolean {
  return KEY.test(text);
}

export function parse(hash: string): Route {
  const [root, key = "", screen = "", id = ""] = hash.replace(/^#?\/?/, "").split("/");
  if (root === "sources") {
    return { screen: "sources" };
  }
  if (root !== "e" || !isKey(key)) {
    return { screen: "home" };
  }
  if (screen === "send") {
    return { screen: "send", key, product: ID.test(id) ? id : "" };
  }
  if (ID.test(id)) {
    switch (screen) {
      case "product":
        return { screen: "product", key, product: id };
      case "version":
        return { screen: "version", key, version: id };
      case "report":
        return { screen: "report", key, version: id };
    }
  }
  return { screen: "space", key };
}

type Screen = "send" | "product" | "version" | "report";

export function link(key: string, screen?: Screen, id?: string): string {
  return ["#/e", key, ...(screen ? [screen] : []), ...(id ? [id] : [])].join("/");
}

/** The key of a link that somebody pastes, whole or not. */
export function keyIn(text: string): string {
  return /sillage_key_[A-Za-z0-9_-]{20,80}/.exec(text)?.[0] ?? "";
}
