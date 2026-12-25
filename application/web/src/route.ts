// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

/** The page is chosen by what follows the # of the address, which no browser sends. */
export type Route = { page: "home" } | { page: "sample" } | { page: "log"; key: string };

export function readRoute(hash: string): Route {
  const [page, key] = hash.replace(/^#\/?/, "").split("/");
  if (page === "log" && key) {
    return { page: "log", key };
  }
  return page === "sample-log" ? { page: "sample" } : { page: "home" };
}

export function useRoute(): Route {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const follow = () => {
      setHash(window.location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  return readRoute(hash);
}
