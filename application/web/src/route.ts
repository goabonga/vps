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
