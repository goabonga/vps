// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Says out loud what an action did, to a person who does not see the page change. */
export function announce(message: string): void {
  const region = document.getElementById("announce");
  if (region) {
    region.textContent = message;
  }
}

/** After an action that took its own button away: the focus goes back to the title. */
export function settle(message: string): void {
  announce(message);
  document.querySelector<HTMLElement>("main h1")?.focus();
}
