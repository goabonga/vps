// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

/** Where the visitor is. It is all after the #, which a browser sends to no server. */
export interface Route {
  /** The secret of the space. */
  link: string;
  api: string;
  view: "" | "uses";
}

const LINK = /^accroc_link_[A-Za-z0-9_-]{43}$/;

export function readRoute(hash: string): Route {
  const values = new URLSearchParams(hash.replace(/^#/, ""));
  const link = values.get("link") ?? "";
  if (!LINK.test(link)) {
    return { link: "", api: "", view: "" };
  }
  const api = values.get("api") ?? "";
  return {
    link,
    api: /^[0-9a-f-]{36}$/.test(api) ? api : "",
    view: values.get("view") === "uses" ? "uses" : "",
  };
}

export function writeRoute({ link, api, view }: Partial<Route>): string {
  const values = new URLSearchParams();
  if (link) values.set("link", link);
  if (api) values.set("api", api);
  if (view) values.set("view", view);
  return `#${values}`;
}

export function useRoute(): Route {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const changed = () => setHash(window.location.hash);
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  return readRoute(hash);
}
