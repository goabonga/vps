// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { useState } from "react";

import type { Dot, Episode, Substance } from "./client";
import { Result } from "./Names";
import { longDay, nameOf, resultOf, shortDay, threshold } from "./words";

const HEIGHT = 200;
const LEFT = 46;
const RIGHT = 12;
const TOP = 30;
const BOTTOM = 26;

const VERDICT = {
  above: "outside",
  within: "within",
  undecided: "cannot be told",
  none: "",
};

/** Round steps that hold every value, from 0 unless the threshold has a lowest value too. */
function ticks(lowest: number, highest: number): number[] {
  const rough = (highest - lowest) / 3 || 1;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((one) => one * power).find((one) => one >= rough) ?? rough;
  const first = Math.floor(lowest / step);
  return Array.from(
    { length: Math.ceil(highest / step) - first + 1 },
    (_, index) => (first + index) * step,
  );
}

function describe(dot: Dot, unit: string, kind: Episode["threshold"]): string {
  const verdict = VERDICT[dot[kind]];
  return `${longDay(dot.day)}: ${resultOf(dot, unit)}${verdict && `, ${verdict}`}`;
}

/** The results of a substance at one point, against the threshold. Points are never mixed. */
export function Timeline({
  substance,
  point,
  kind,
}: {
  substance: Substance;
  point: string;
  kind: Episode["threshold"];
}) {
  const dots = substance.series.filter((dot) => dot.point === point);
  const drawn = dots.filter((dot) => dot.number !== null && dot.kind !== "text");
  const [active, setActive] = useState<Dot>();
  // The text keeps its size on a phone: the drawing gets narrower, not smaller.
  const [width] = useState(() => (window.innerWidth < 600 ? 340 : 640));
  const bound = kind === "limit" ? substance.limit_bound : substance.reference_bound;
  const lines = [bound?.low, bound?.high].filter((line) => line !== null && line !== undefined);

  if (dots.length < 2) {
    return null;
  }
  const start = Date.parse(dots[0]!.day);
  const span = Date.parse(dots.at(-1)!.day) - start || 1;
  const values = [...drawn.map((dot) => dot.number ?? 0), ...lines];
  const steps = ticks(Math.min(bound?.low ?? 0, ...values), Math.max(...values) || 1);
  const lowest = steps[0]!;
  const highest = steps.at(-1)!;
  const x = (day: string) => LEFT + ((Date.parse(day) - start) / span) * (width - LEFT - RIGHT);
  const y = (value: number) =>
    HEIGHT - BOTTOM - ((value - lowest) / (highest - lowest)) * (HEIGHT - TOP - BOTTOM);
  const format = (value: number) => value.toLocaleString("en-GB", { maximumSignificantDigits: 3 });

  return (
    <figure className="timeline">
      {drawn.length > 1 && (
        <>
          <svg
            viewBox={`0 0 ${width} ${HEIGHT}`}
            role="img"
            aria-label={`${nameOf(substance)}: ${dots.length} results from ${longDay(dots[0]!.day)} to ${longDay(dots.at(-1)!.day)}. The table below gives them all.`}
            onPointerLeave={() => setActive(undefined)}
          >
            <defs>
              <pattern
                id="hatch"
                width="5"
                height="5"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <line x1="0" y1="0" x2="0" y2="5" className="hatch" />
              </pattern>
            </defs>
            {steps.map((step) => (
              <g key={step}>
                <line x1={LEFT} x2={width - RIGHT} y1={y(step)} y2={y(step)} className="grid" />
                <text x={LEFT - 6} y={y(step) + 4} textAnchor="end">
                  {format(step)}
                </text>
              </g>
            ))}
            <text x={LEFT} y={HEIGHT - 6}>
              {shortDay(dots[0]!.day)}
            </text>
            <text x={width - RIGHT} y={HEIGHT - 6} textAnchor="end">
              {shortDay(dots.at(-1)!.day)}
            </text>
            {drawn.map((dot, index) =>
              dot.kind === "below" ? (
                <rect
                  key={index}
                  x={x(dot.day) - 4}
                  y={y(dot.number ?? 0)}
                  width="8"
                  height={y(lowest) - y(dot.number ?? 0)}
                  className="unknown"
                  fill="url(#hatch)"
                />
              ) : (
                <circle
                  key={index}
                  cx={x(dot.day)}
                  cy={y(dot.number ?? 0)}
                  r="5"
                  className={dot[kind] === "above" ? "dot dot-above" : "dot"}
                />
              ),
            )}
            {lines.map((line) => (
              <line
                key={line}
                x1={LEFT}
                x2={width - RIGHT}
                y1={y(line)}
                y2={y(line)}
                className="limit"
              />
            ))}
            <line x1={LEFT} x2={LEFT + 26} y1="8" y2="8" className="limit" />
            <text x={LEFT + 34} y="12" className="limit-name">
              {kind}: {threshold(substance[kind])}
            </text>
            {drawn.map((dot, index) => (
              <circle
                key={index}
                cx={x(dot.day)}
                cy={y(dot.number ?? 0)}
                r="13"
                className={dot === active ? "target target-active" : "target"}
                onPointerEnter={() => setActive(dot)}
              />
            ))}
          </svg>
          <figcaption>
            {active
              ? describe(active, substance.unit, kind)
              : "A dot: a measured value. A hatched column: the laboratory only knows that the value is somewhere in it."}
          </figcaption>
        </>
      )}
      <details>
        <summary>The {dots.length} results in a table</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Result</th>
              <th scope="col">{kind === "limit" ? "Limit" : "Reference"}</th>
            </tr>
          </thead>
          <tbody>
            {[...dots].reverse().map((dot, index) => (
              <tr key={index}>
                <td>{shortDay(dot.day)}</td>
                <td>
                  <Result reading={dot} unit={substance.unit} />
                </td>
                <td>{VERDICT[dot[kind]] || "does not apply"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
