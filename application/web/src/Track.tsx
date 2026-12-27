// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type Basket, isHeld, type Line, type Piece, type Planting } from "./client";
import { type Axis, span } from "./axis";
import { addWeeks, between, dayOf, monthOf, named, numberOf, range } from "./weeks";
import { beds, CROPS, plantingName } from "./words";

export function Months({ axis, now }: { axis: Axis; now: string }) {
  const weeks = range(axis.first, addWeeks(axis.first, axis.count - 1));
  return (
    <div className="months" aria-hidden="true">
      {weeks.map((week, index) => (
        <span
          key={week}
          className={week === now ? "here" : ""}
          style={span(axis, week, week)}
          title={named(week)}
        >
          {(index === 0 || monthOf(week) !== monthOf(weeks[index - 1] ?? "")) && (
            <b>{monthOf(week)}</b>
          )}
          <i>{numberOf(week)}</i>
        </span>
      ))}
    </div>
  );
}

/** What the drawing says, for who does not see it. */
function told(line: Line, planting: Planting, late: boolean): string {
  const nursery = planting.sow === planting.plant ? "" : `sowing ${named(planting.sow)}, `;
  const served = planting.first
    ? `, for the baskets from ${dayOf(planting.first)} to ${dayOf(planting.last ?? planting.first)}`
    : "";
  return `${plantingName(line.crop, planting)}: ${nursery}in the bed ${named(planting.plant)}, harvest from ${named(planting.ready)}, ${beds(planting.quarters)}${served}${late ? ", changed since" : ""}`;
}

/**
 * A vegetable, read from the right to the left: its baskets, the harvest, the weeks in the bed,
 * then the weeks as young plants, down to the sowing.
 */
export function Track({
  line,
  axis,
  baskets,
  plantings,
  pieces,
  onOpen,
}: {
  line: Line;
  axis: Axis;
  baskets: Basket[];
  plantings: Planting[];
  pieces: Piece[];
  onOpen: (key: string) => void;
}) {
  return (
    <div className="track" style={{ "--hue": CROPS[line.crop]?.hue ?? 0 }}>
      <div className="wanted" aria-hidden="true">
        {baskets.map((basket) => {
          const item = basket.items.find((one) => one.line === line.id);
          if (!item) {
            return null;
          }
          return (
            <span
              key={basket.week}
              className={isHeld(item) ? "held" : "missing"}
              style={span(axis, basket.week, basket.week)}
            />
          );
        })}
      </div>
      {plantings.map((planting) => {
        const real = pieces.filter((piece) => piece.planting === planting.key);
        // The first piece that is really planted tells the dates.
        const piece = real.find((one) => one.state === "ok") ?? real[0];
        const moved = piece !== undefined && piece.start !== planting.plant;
        const shift = piece ? between(planting.plant, piece.start) : 0;
        const state = piece?.state ?? "no_room";
        const plant = piece?.start ?? planting.plant;
        const ready = piece?.ready ?? planting.ready;
        const end = piece?.free && piece.free >= ready ? piece.free : ready;
        const stop = state === "lost" && piece?.free ? piece.free : end;
        const sow = addWeeks(planting.sow, shift);
        return (
          <button
            key={planting.key}
            type="button"
            className={`planting ${state}${moved ? " moved" : ""}`}
            style={span(axis, sow, stop < sow ? sow : stop)}
            aria-label={told(line, planting, moved || state !== "ok")}
            onClick={() => onOpen(planting.key)}
          >
            <span
              className="nursery"
              style={{ flexGrow: Math.max(0, between(sow, plant)) }}
              hidden={sow >= plant}
            />
            <span className="growth" style={{ flexGrow: Math.max(1, between(plant, ready)) }}>
              {state === "lost" ? "lost" : state === "ok" ? "" : "not planted"}
            </span>
            {state === "ok" && (
              <span className="harvest" style={{ flexGrow: between(ready, stop) + 1 }} />
            )}
          </button>
        );
      })}
    </div>
  );
}
