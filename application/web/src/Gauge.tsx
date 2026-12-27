// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import type { Bound, Reading } from "./client";
import { numberOf } from "./words";

/** How far the track goes: one and a half times the limit. */
const TRACK = 1.5;

/** A result beside its limit, which is at the same place on every gauge.
 *
 * Hatched: the laboratory only knows that the value is somewhere in there. Dashed: nobody
 * looked. The words beside it say the same, so it is hidden from screen readers.
 */
export function Gauge({ reading, bound }: { reading: Reading | null; bound: Bound | null }) {
  if (!reading) {
    return <span className="gauge gauge-empty" aria-hidden="true" />;
  }
  const limit = bound?.high;
  if (!limit) {
    return <span className="gauge gauge-none" aria-hidden="true" />;
  }
  const number = numberOf(reading.text);
  const share = number === null ? 0 : Math.min(1, number / limit / TRACK);
  const kind = reading.kind === "below" ? "gauge-unknown" : `gauge-${reading.limit}`;
  return (
    <span className="gauge" aria-hidden="true">
      <span className={`gauge-fill ${kind}`} style={{ inlineSize: `${share * 100}%` }} />
      <span className="gauge-limit" />
    </span>
  );
}
