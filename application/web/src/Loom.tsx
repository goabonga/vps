// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Thread } from "./client";
import { plural } from "./text";

const HEIGHT = 120;
const MIDDLE = HEIGHT / 2;

/**
 * Every operation of the API is a thread that goes from the old version to the new one. The ones
 * that the team uses are thick: a broken one hangs, one to check has a knot.
 */
export function Loom({
  threads,
  before,
  after,
}: {
  threads: Thread[];
  before: string;
  after: string;
}) {
  const used = threads.filter(([, , mine]) => mine);
  const broken = used.filter(([, state]) => state === "breaks").length;
  const knots = used.filter(([, state]) => state === "check").length;
  const step = Math.max(2, 900 / Math.max(threads.length, 1));
  const width = Math.max(threads.length, 1) * step;
  const label =
    `${plural(threads.length, "operation")} in the API, ${used.length} used by you: ` +
    `${broken} broken, ${knots} to check.`;
  return (
    <figure className="loom">
      <span className="edge">{before || "before"}</span>
      <svg
        viewBox={`0 0 ${width} ${HEIGHT}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={label}
      >
        {/* The ones of the team come last, above the others. */}
        {[false, true].map((mine) =>
          threads.map(
            ([name, state, used], index) =>
              Boolean(used) === mine && (
                <Strand
                  key={index}
                  x={(index + 0.5) * step}
                  name={name}
                  state={state}
                  mine={mine}
                  dense={step < 8}
                />
              ),
          ),
        )}
      </svg>
      <span className="edge">{after || "after"}</span>
      <figcaption>
        Each thread is an operation of the API. <b>Yours are thick</b>: torn when they break,
        knotted when they are to check. The others move without touching you.
      </figcaption>
    </figure>
  );
}

function Strand({
  x,
  name,
  state,
  mine,
  dense,
}: {
  x: number;
  name: string;
  state: string;
  mine: boolean;
  dense: boolean;
}) {
  if (!mine) {
    const gone = state === "removed";
    return (
      <g className={dense ? "strand dense" : "strand"}>
        <title>{name}</title>
        <path d={gone ? `M${x} 0V${MIDDLE - 12}` : `M${x} 0V${HEIGHT}`} />
        {state === "changed" && !dense && <path d={`M${x - 3} ${MIDDLE + 4}l6 -8`} />}
      </g>
    );
  }
  const broken = state === "breaks";
  const knot = state === "check";
  const shape = broken
    ? `M${x} 0V${MIDDLE - 22}q0 10 -5 14M${x} ${HEIGHT}V${MIDDLE + 22}q0 -10 5 -14`
    : `M${x} 0V${HEIGHT}`;
  return (
    <g className={`strand ${broken ? "breaks" : knot ? "check" : "mine"}`}>
      <title>{`${name}: ${broken ? "breaks" : knot ? "to check" : "holds"}`}</title>
      <path className="halo" d={`M${x} 0V${HEIGHT}`} />
      <path d={shape} />
      {knot && <ellipse cx={x} cy={MIDDLE} rx={7} ry={7} stroke="none" />}
    </g>
  );
}
