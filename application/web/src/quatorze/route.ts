// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Everything is after the # of the address, which a browser sends to no server: the secret of
 * a kitchen is in no log and in no Referer. */
export type Route =
  | { page: "home" }
  | { page: "kitchen"; secret: string; view: string; id: string }
  | { page: "print"; menu: string; number: number }
  | { page: "public"; code: string };

export function readRoute(hash: string): Route {
  const [page = "", first = "", second = "", third = ""] = hash.replace(/^#\/?/, "").split("/");
  if (page === "k" && first) {
    return { page: "kitchen", secret: first, view: second || "menu", id: third };
  }
  if (page === "p" && first && /^\d+$/.test(second)) {
    return { page: "print", menu: first, number: Number(second) };
  }
  if (page === "m" && first) {
    return { page: "public", code: first };
  }
  return { page: "home" };
}

export function kitchenPath(secret: string, view = "menu", id = ""): string {
  return `#/k/${secret}/${view}${id ? `/${id}` : ""}`;
}

/** Without the secret: a browser writes the address of the page on the paper. */
export function printPath(menu: string, number: number): string {
  return `#/p/${menu}/${number}`;
}

export function publicPath(code: string): string {
  return `#/m/${code}`;
}

export function absolute(path: string): string {
  return `${window.location.origin}${window.location.pathname}${path}`;
}

/** Goes on to another view when a change is saved, unless the person already went elsewhere. */
export function goOn(from: string, to: string): void {
  if (window.location.hash === from) window.location.hash = to;
}
