// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Profile, Trade } from "./client";
import { euros } from "./words";

/** The profile in one line. */
export function Summary({ profile, trades }: { profile: Profile; trades: Trade[] }) {
  const names = new Map(trades.map(({ slug, label }) => [slug, label]));
  const parts = [
    profile.trades.map((slug) => names.get(slug) ?? slug).join(" + "),
    `${profile.radius} km around ${profile.town || profile.postcode}`,
    profile.turnover ? `${euros(profile.turnover)} a year` : "turnover not said",
    ...profile.qualifications,
    ...profile.refused.map((word) => `no “${word}”`),
  ];
  return (
    <ul className="summary" aria-label="Your description">
      {parts.map((part) => (
        <li key={part}>{part}</li>
      ))}
    </ul>
  );
}
