// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Solution } from "./api";

const WIDTH = 640;
const GROUND = 344;
const BEAM = 116;
const COLUMN = 64;
const MOST = 6;

/**
 * The section of a pier: each solution is a column, made of one lift of concrete for each of its
 * versions, and the beam that they carry together holds the deck.
 */
export function Drawing({ solutions }: { solutions: Solution[] }) {
  const shown = solutions.slice(0, 5);
  const step = (WIDTH - 200) / Math.max(1, shown.length);
  const lift = (GROUND - BEAM - 34) / MOST;
  return (
    <svg className="drawing" viewBox={`0 0 ${WIDTH} 420`} aria-hidden="true" focusable="false">
      <defs>
        <pattern id="earth" width="10" height="10" patternUnits="userSpaceOnUse">
          <path d="M0 10 10 0" className="hair" />
        </pattern>
      </defs>
      <g className="deck">
        <path d="M0 52H640V74H604L584 92H56L36 74H0Z" />
        <text x="320" y="69">
          YOUR APPLICATIONS
        </text>
      </g>
      <g className="bearings">
        <rect x="112" y="92" width="26" height="6" />
        <rect x="502" y="92" width="26" height="6" />
      </g>
      <path className="beam" d={`M64 98H576V${BEAM + 14}L548 ${BEAM + 34}H92L64 ${BEAM + 14}Z`} />
      <text className="beam-name" x="320" y="131">
        CHEVÊTRE
      </text>
      {shown.map((solution, index) => {
        const x = 100 + step * (index + 0.5) - COLUMN / 2;
        const lifts = Math.min(MOST, solution.versions.length);
        const top = BEAM + 34;
        const height = lift * MOST - 0;
        return (
          <g key={solution.slug} className={solution.free ? "column free" : "column"}>
            <rect x={x} y={top} width={COLUMN} height={GROUND - top} />
            {Array.from({ length: lifts - 1 }, (_, at) => (
              <path
                key={at}
                className="joint"
                d={`M${x} ${GROUND - (height / lifts) * (at + 1)}h${COLUMN}`}
              />
            ))}
            <text x={x + COLUMN / 2} y={GROUND - 12}>
              {solution.versions[0]?.number}
            </text>
          </g>
        );
      })}
      <path className="footing" d={`M72 ${GROUND}H568V${GROUND + 26}H72Z`} />
      <path className="ground" d={`M0 ${GROUND}H72V${GROUND + 26}H568V${GROUND}H640V420H0Z`} />
      <path className="line" d={`M0 ${GROUND}H72M568 ${GROUND}H640`} />
      <g className="dimension">
        <path d="M64 22H576M64 14V88M576 14V88M58 28 70 16M570 28 582 16" />
        <text x="320" y="16">
          one pier per solution, one lift per version
        </text>
      </g>
    </svg>
  );
}
