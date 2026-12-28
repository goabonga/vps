// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

const NAME = "guest";

/**
 * When somebody came as a guest in this browser, to not ask again. Nothing else is kept in it,
 * nothing of it is sent, and a browser that keeps nothing asks each time.
 */
export function lastGuest(): Date | null {
  try {
    const date = new Date(window.localStorage.getItem(NAME) ?? "");
    return Number.isNaN(date.getTime()) ? null : date;
  } catch {
    return null;
  }
}

export function rememberGuest(): void {
  try {
    window.localStorage.setItem(NAME, new Date().toISOString());
  } catch {
    // The login is asked again at the next visit.
  }
}

export function forgetGuest(): void {
  try {
    window.localStorage.removeItem(NAME);
  } catch {
    // Nothing was kept.
  }
}
