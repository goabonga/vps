// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The page that an address opens. The secret stays after the #, which no server receives. */
export type Route = { page: "home" } | { page: "event"; secret: string };

export function readRoute(hash: string): Route {
  const found = /^#\/coordinator\/(piedleve_[\w-]+)$/.exec(hash);
  if (!found) {
    return { page: "home" };
  }
  return { page: "event", secret: found[1] ?? "" };
}

export function eventHash(secret: string): string {
  return `#/coordinator/${secret}`;
}
