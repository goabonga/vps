// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Report } from "./client";
import { type Stitch, stitches, told } from "./stitches";

const STEP = 34;
const MIDDLE = 14;

/** What joins two reports: loose stitches while the fault is there, a whole thread once mended. */
function joint(from: Stitch, to: Stitch): string | null {
  if (to === "before" || from === "before") {
    return null;
  }
  return from === "fixed" || from === "whole" ? "whole" : "loose";
}

function Knot({ stitch, x }: { stitch: Stitch; x: number }) {
  const y = MIDDLE;
  switch (stitch) {
    case "seen":
      return <path className="seen" d={`M${x - 6} ${y - 6}l12 12m0 -12l-12 12`} />;
    case "partly":
      return <path className="seen" d={`M${x - 6} ${y - 6}l12 12`} />;
    case "fixed":
      return (
        <g className="fixed">
          <circle cx={x} cy={y} r="8" />
          <path d={`M${x - 4} ${y}l3 3.5l5 -6.5`} />
        </g>
      );
    case "doubt":
      return (
        <text className="doubt" x={x} y={y + 6} textAnchor="middle">
          ?
        </text>
      );
    case "away":
      return <circle className="away" cx={x} cy={y} r="2.5" />;
    default:
      return null;
  }
}

/** The life of a fault, one step for each report. The words say the same as the drawing. */
export function Thread({ thread, reports }: { thread: string; reports: Report[] }) {
  const all = stitches(thread);
  // The last reports are the ones that count when there are many.
  const shown = all.slice(-12);
  const width = shown.length * STEP;
  const x = (index: number) => index * STEP + STEP / 2;
  if (shown.length === 0) {
    return null;
  }
  return (
    <div className="thread">
      <svg viewBox={`0 0 ${width} 28`} width={width} height="28" aria-hidden="true">
        {shown.slice(1).map((stitch, index) => {
          const kind = joint(shown[index]!, stitch);
          return (
            kind && (
              <line
                key={index}
                className={kind}
                x1={x(index) + 11}
                x2={x(index + 1) - 11}
                y1={MIDDLE}
                y2={MIDDLE}
              />
            )
          );
        })}
        {shown.map((stitch, index) => (
          <Knot key={index} stitch={stitch} x={x(index)} />
        ))}
      </svg>
      <span className="unseen">{told(thread, reports)}</span>
    </div>
  );
}

const LEGEND: [string, string][] = [
  ["x", "present"],
  ["~", "partly corrected"],
  ["o", "corrected, checked"],
  ["?", "the tool cannot tell"],
  [".", "not looked at"],
];

export function Legend() {
  return (
    <ul
      className="legend"
      aria-label="How to read a thread: one mark for each report, from the oldest to the latest"
    >
      {LEGEND.map(([letter, words]) => (
        <li key={letter}>
          <svg viewBox="0 0 34 28" width="34" height="28" aria-hidden="true">
            <Knot stitch={stitches(letter)[0]!} x={STEP / 2} />
          </svg>
          {words}
        </li>
      ))}
    </ul>
  );
}
