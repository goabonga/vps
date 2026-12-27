// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What this device remembers. A browser may refuse to remember anything: the application
 * then works without it. */
export interface Known {
  secret: string;
  name: string;
}

const KITCHENS = "quatorze.kitchens";
const CURRENT = "quatorze.current";

function read<T>(storage: () => Storage, key: string, fallback: T): T {
  try {
    return (JSON.parse(storage().getItem(key) ?? "null") as T | null) ?? fallback;
  } catch {
    return fallback;
  }
}

function write(storage: () => Storage, key: string, value: unknown): void {
  try {
    storage().setItem(key, JSON.stringify(value));
  } catch {
    // Private browsing, or no space left.
  }
}

const local = () => window.localStorage;
const session = () => window.sessionStorage;

export function knownKitchens(): Known[] {
  const known = read<unknown>(local, KITCHENS, []);
  return Array.isArray(known) ? (known as Known[]) : [];
}

export function remember(kitchen: Known): void {
  const others = knownKitchens().filter((known) => known.secret !== kitchen.secret);
  write(local, KITCHENS, [kitchen, ...others].slice(0, 20));
}

export function forget(secret: string): void {
  write(
    local,
    KITCHENS,
    knownKitchens().filter((known) => known.secret !== secret),
  );
}

/** The kitchen of this tab, for the pages to print, whose address does not hold its secret. */
export function currentSecret(): string {
  return read(session, CURRENT, "");
}

export function setCurrentSecret(secret: string): void {
  write(session, CURRENT, secret);
}
