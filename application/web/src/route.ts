// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

function current(): string[] {
  return window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
}

/** The parts of the address after "#/". The server only has one page. */
export function useRoute(): string[] {
  const [parts, setParts] = useState(current);
  useEffect(() => {
    const change = () => setParts(current());
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  return parts;
}

export function go(path: string): void {
  window.location.hash = path;
}

const AFTER = "inference:after";

/** Where to go once signed in: the link of the email opens another tab. */
export function remember(path: string): void {
  localStorage.setItem(AFTER, path);
}

export function afterSignIn(): string {
  const path = localStorage.getItem(AFTER);
  localStorage.removeItem(AFTER);
  return path?.startsWith("/") ? path : "/account";
}
