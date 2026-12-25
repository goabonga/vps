// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useEffect, useRef } from "react";

import type { Kind, Taken } from "./client";
import { long, short } from "./days";
import { KINDS } from "./words";

/** The title of a screen. It takes the focus when the screen changes, so it is read aloud. */
export function Title({ children }: { children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <h1 ref={heading} tabIndex={-1}>
      {children}
    </h1>
  );
}

export function Problem({ children }: { children: string }) {
  return (
    <p className="problem" role="alert">
      {children}
    </p>
  );
}

/** Counts with one thumb. The number can also be typed. */
export function Stepper({
  label,
  value,
  max,
  tens = false,
  onChange,
}: {
  label: string;
  value: number;
  max: number;
  /** A button to go ten by ten. */
  tens?: boolean;
  onChange: (value: number) => void;
}) {
  const set = (next: number) => onChange(Math.max(0, Math.min(max, next || 0)));
  return (
    <div className="stepper" role="group" aria-label={label}>
      <button
        type="button"
        aria-label={`One less, ${label}`}
        disabled={value <= 0}
        onClick={() => set(value - 1)}
      >
        −
      </button>
      <input
        aria-label={`Number, ${label}`}
        inputMode="numeric"
        pattern="[0-9]*"
        value={value}
        onFocus={(event) => event.target.select()}
        onChange={(event) => set(Number.parseInt(event.target.value.replace(/\D/g, ""), 10))}
      />
      <button
        type="button"
        aria-label={`One more, ${label}`}
        disabled={value >= max}
        onClick={() => set(value + 1)}
      >
        +
      </button>
      {tens && (
        <button
          type="button"
          className="tens"
          aria-label={`+10, ${label}`}
          disabled={value >= max}
          onClick={() => set(value + 10)}
        >
          +10
        </button>
      )}
    </div>
  );
}

const ORDER: Kind[] = ["promised", "out", "late", "dirty", "broken", "missing"];

/** The shelf of an item: what is free, then what is not, each with its own pattern. The same
 * numbers are written next to it. */
export function Shelf({ stock, free, why }: { stock: number; free: number; why: Taken[] }) {
  const parts = ORDER.map((kind) => ({
    kind,
    count: why.filter((one) => one.kind === kind).reduce((sum, one) => sum + one.quantity, 0),
  })).filter((part) => part.count > 0);
  // Two loans of the same week may use the same chairs on different days.
  const taken = parts.reduce((sum, part) => sum + part.count, 0);
  const scale = taken > 0 ? (stock - free) / taken : 0;
  return (
    <div className="shelf" aria-hidden="true">
      {free > 0 && <span className="free" style={{ flexGrow: free }} />}
      {parts.map((part) => (
        <span
          key={part.kind}
          className={part.kind}
          style={{ flexGrow: Math.max(part.count * scale, stock / 100) }}
        />
      ))}
    </div>
  );
}

/** Why some of an item is not free, with a name for each. */
export function Why({ why, href }: { why: Taken[]; href?: (loan: string) => string }) {
  return (
    <ul className="why">
      {why.map((one, index) => (
        <li key={index}>
          <span className={`dot ${one.kind}`} aria-hidden="true" />
          <strong>{one.quantity}</strong> {KINDS[one.kind]}
          {one.borrower &&
            (one.loan_id && href ? (
              <>
                {", "}
                <a href={href(one.loan_id)}>{one.borrower}</a>
              </>
            ) : (
              <>, after {one.borrower}</>
            ))}
          {one.kind === "late" && one.last_day && <> (expected {short(one.last_day)})</>}
          {one.kind !== "late" && one.last_day && <> until {long(one.last_day)}</>}
          {one.kind !== "late" && !one.last_day && <>, no date</>}
        </li>
      ))}
    </ul>
  );
}
