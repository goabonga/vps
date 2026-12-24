// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useSyncExternalStore } from "react";

/** What is after the # of the address, which a browser never sends to a server. */
export type Route = { page: "home" } | { page: "example" } | { page: "space"; key: string };

export function readRoute(hash: string): Route {
  if (hash === "#example") {
    return { page: "example" };
  }
  const key = /^#(veillee_[\w-]{20,60})$/.exec(hash)?.[1];
  return key ? { page: "space", key } : { page: "home" };
}

function subscribe(changed: () => void) {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
}

export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}
