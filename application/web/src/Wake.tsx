// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Month } from "./client";
import { day, month, t } from "./texts";

function at(date: string): number {
  return new Date(date.length === 7 ? `${date}-15T12:00` : `${date}T12:00`).getTime();
}

/** The time that the wakes of a product share: from its first version to today. */
export interface Scale {
  start: number;
  end: number;
}

function place(scale: Scale, moment: number): number {
  const position = (moment - scale.start) / (scale.end - scale.start);
  return Math.min(100, Math.max(0, position * 100));
}

export interface Trip {
  name: string;
  shipped_on: string;
  supported_until: string | null;
  months: Month[];
}

/**
 * The wake of a version: it opens on the day it shipped, and widens until today. The marks are
 * the months when vulnerabilities of its components were published.
 */
export function Wake({ trip, scale }: { trip: Trip; scale: Scale }) {
  const start = place(scale, at(trip.shipped_on));
  const ended = trip.supported_until ? place(scale, at(trip.supported_until)) : 100;
  const later = trip.months.reduce((sum, one) => sum + one.count, 0);
  // The wakes that are as old are as wide.
  const spread = (position: number) => (Math.max(0, position - start) / 100) * 17;
  const stop = Math.max(start, Math.min(100, ended));

  return (
    <div className="wake" role="img" aria-label={t.chartOf(trip.name, day(trip.shipped_on), later)}>
      <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
        <path
          className="wake-water"
          d={`M${start} 20 L${stop} ${20 - spread(stop)} V${20 + spread(stop)} Z`}
        />
        <path
          className="wake-old"
          d={`M${stop} ${20 - spread(stop)} L100 ${20 - spread(100)} V${20 + spread(100)} L${stop} ${20 + spread(stop)} Z`}
        />
        <path className="wake-line" d={`M${start} 20 H${stop}`} />
        <path className="wake-line wake-line-old" d={`M${stop} 20 H100`} />
      </svg>
      <span className="wake-start" style={{ left: `${start}%` }} />
      {trip.months.map((one) => {
        const size = 8 + Math.min(14, 3 * Math.sqrt(one.count));
        return (
          <span
            key={one.month}
            className={`mark level-${one.severity} ${one.open ? "mark-open" : ""}`}
            title={t.monthMark(month(one.month), one.count, one.open)}
            style={{ left: `${place(scale, at(one.month))}%`, width: size, height: size }}
          />
        );
      })}
    </div>
  );
}

/** The years under the wakes. */
export function Axis({ scale }: { scale: Scale }) {
  const first = new Date(scale.start).getFullYear() + 1;
  const last = new Date(scale.end).getFullYear();
  const step = Math.ceil((last - first + 1) / 6);
  const years = [];
  for (let year = first; year <= last; year += step) {
    const left = place(scale, at(`${year}-01-01`));
    if (left > 5 && left < 82) {
      years.push({ year, left });
    }
  }
  return (
    <div className="axis" aria-hidden="true">
      {years.map(({ year, left }) => (
        <span key={year} style={{ left: `${left}%` }}>
          {year}
        </span>
      ))}
      <span className="axis-today">{t.today}</span>
    </div>
  );
}

export function Legend() {
  return (
    <ul className="legend" aria-hidden="true">
      <li>
        <span className="key-line" />
        {t.legend.line}
      </li>
      <li>
        <span className="key-line key-line-old" />
        {t.legend.dashed}
      </li>
      <li>
        <span className="mark mark-open level-high" />
        {t.legend.open}
      </li>
      <li>
        <span className="mark level-high" />
        {t.legend.settled}
      </li>
    </ul>
  );
}
