// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The page that an address opens. The secret stays after the #, which no server receives. */
export type Route =
  { page: "home" } | { page: "event"; secret: string } | { page: "mine"; secret: string };

const PAGES = { coordinator: "event", volunteer: "mine" } as const;

export function readRoute(hash: string): Route {
  const found = /^#\/(coordinator|volunteer)\/(piedleve_[\w-]+)$/.exec(hash);
  if (!found) {
    return { page: "home" };
  }
  return { page: PAGES[found[1] as keyof typeof PAGES], secret: found[2] ?? "" };
}

export function eventHash(secret: string): string {
  return `#/coordinator/${secret}`;
}

/** The whole address of the page of a volunteer, to send. */
export function ownLink(secret: string): string {
  return `${location.origin}${location.pathname}#/volunteer/${secret}`;
}
