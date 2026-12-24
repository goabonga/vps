// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The address of a screen is after the #, so the server has a single page to serve. */

export type Route =
  | { name: "home" }
  | { name: "actions" }
  | { name: "action"; action: string; tag: string }
  | { name: "register" }
  | { name: "lost" };

const ACTION = /^\/actions\/([A-Za-z0-9-]+\/[A-Za-z0-9._-]+)$/;

export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#/, "").split("?", 2);
  if (path === "" || path === "/") {
    return { name: "home" };
  }
  if (path === "/actions" || path === "/register") {
    return { name: path === "/actions" ? "actions" : "register" };
  }
  const action = ACTION.exec(path)?.[1];
  if (action) {
    return { name: "action", action, tag: new URLSearchParams(query).get("tag") ?? "" };
  }
  return { name: "lost" };
}

export function actionLink(action: string, tag = ""): string {
  return `#/actions/${action}${tag ? `?${new URLSearchParams({ tag }).toString()}` : ""}`;
}
