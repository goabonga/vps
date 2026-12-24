// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type KeyboardEvent, type PointerEvent, useEffect, useMemo, useRef, useState } from "react";

import { type Curve, instantAt } from "./curve";
import { type Colours, type OffPeak, isSummer } from "./tariff";
import { addDays, wallAt } from "./time";
import { clock, day as dayName, kwh, plural } from "./words";

const ROWS = 48;
const HEIGHT = 240;
const COLOUR_NAMES = { blue: "blue day", white: "white day", red: "red day" };

interface Cell {
  column: number;
  row: number;
}

/** The half-hours of a day by row of the clock. An hour that October repeats is an average. */
function cellsOf(curve: Curve): { wh: Float64Array; estimated: Uint8Array } {
  const wh = new Float64Array(curve.days.length * ROWS).fill(NaN);
  const estimated = new Uint8Array(wh.length);
  curve.days.forEach((day, column) => {
    for (let slot = day.from; slot < day.to; slot += 1) {
      const at = column * ROWS + Math.floor(wallAt(instantAt(curve, slot)).minute / 30);
      const value = curve.wh[slot]!;
      wh[at] = Number.isNaN(wh[at]) ? value : (wh[at]! + value) / 2;
      estimated[at] = curve.estimated[slot]!;
    }
  });
  return { wh, estimated };
}

function rgb(text: string): number[] {
  const value = parseInt(text.trim().slice(1), 16);
  return [value >> 16, (value >> 8) & 255, value & 255];
}

/** One column for each day, one row for each half-hour, darker or lighter with the power. */
function paint(canvas: HTMLCanvasElement, cells: Float64Array, top: number) {
  const context = canvas.getContext("2d");
  if (!context) return;
  const style = getComputedStyle(canvas);
  const ramp = [0, 1, 2, 3].map((step) => rgb(style.getPropertyValue(`--heat-${step}`)));
  const image = context.createImageData(canvas.width, ROWS);
  cells.forEach((wh, index) => {
    if (Number.isNaN(wh)) return;
    const [column, row] = [Math.floor(index / ROWS), index % ROWS];
    const place = Math.min(1, Math.sqrt(wh / top)) * (ramp.length - 1);
    const step = Math.min(ramp.length - 2, Math.floor(place));
    const pixel = (row * canvas.width + column) * 4;
    ramp[step]!.forEach((from, part) => {
      image.data[pixel + part] = from + (ramp[step + 1]![part]! - from) * (place - step);
    });
    image.data[pixel + 3] = 255;
  });
  context.putImageData(image, 0, 0);
}

/** The whole year at a glance: the habits of a house are lines on it. */
export function Carpet({
  curve,
  offPeak,
  colours,
}: {
  curve: Curve;
  offPeak: OffPeak;
  colours: Colours;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [cell, setCell] = useState<Cell>();
  const { wh, estimated } = useMemo(() => cellsOf(curve), [curve]);
  const days = curve.days.length;
  const top = useMemo(() => {
    const known = wh.filter((one) => !Number.isNaN(one)).sort();
    return Math.max(1, known[Math.floor(known.length * 0.995)] ?? 1);
  }, [wh]);

  useEffect(() => {
    const dark = window.matchMedia?.("(prefers-color-scheme: dark)");
    const draw = () => canvas.current && paint(canvas.current, wh, top);
    draw();
    dark?.addEventListener("change", draw);
    return () => dark?.removeEventListener("change", draw);
  }, [wh, top]);

  // The days of one season follow each other: their limits are drawn at once.
  const lines = useMemo(() => {
    const seasons: { from: number; to: number; summer: boolean }[] = [];
    curve.days.forEach(({ date }, index) => {
      const summer = isSummer(date);
      const last = seasons.at(-1);
      if (last?.summer === summer) last.to = index + 1;
      else seasons.push({ from: index, to: index + 1, summer });
    });
    return seasons.flatMap(({ from, to, summer }) =>
      (summer ? offPeak.summer : offPeak.winter)
        .flatMap((range) => [range.from, range.to])
        .map((minute) => ({ from, to, minute })),
    );
  }, [curve, offPeak]);

  const months = curve.days.flatMap(({ date }, index) =>
    date.endsWith("-01") ? [{ index, date }] : [],
  );

  const point = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const place = (at: number, size: number, count: number) =>
      Math.max(0, Math.min(count - 1, Math.floor((at / size) * count)));
    setCell({
      column: place(event.clientX - box.left, box.width, days),
      row: place(event.clientY - box.top, box.height, ROWS),
    });
  };
  const step = (event: KeyboardEvent) => {
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
      PageUp: [-7, 0],
      PageDown: [7, 0],
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    const { column, row } = cell ?? { column: 0, row: 0 };
    setCell({
      column: Math.max(0, Math.min(days - 1, column + move[0])),
      row: Math.max(0, Math.min(ROWS - 1, row + move[1])),
    });
  };

  const shown = cell && curve.days[cell.column]!;
  const value = cell ? wh[cell.column * ROWS + cell.row]! : NaN;
  const colour = cell && colours(cell.row < 12 ? addDays(shown!.date, -1) : shown!.date);
  const text = cell
    ? [
        `${dayName(shown!.date)}, ${clock(cell.row * 30)}`,
        Number.isNaN(value)
          ? "no measure"
          : `${(value / 1000).toLocaleString("en-GB", { maximumFractionDigits: 2 })} kWh in half an hour${
              estimated[cell.column * ROWS + cell.row] ? ", estimated" : ""
            }`,
        ...(colour ? [COLOUR_NAMES[colour]] : []),
      ].join(" · ")
    : "Move over the picture, or use the arrow keys, to read a half-hour.";

  const total = wh.reduce((sum, one) => sum + (one || 0), 0);
  return (
    <figure className="carpet">
      <div className="carpet-hours" aria-hidden="true">
        {[0, 6, 12, 18, 24].map((hour) => (
          <span key={hour} style={{ top: `${(hour / 24) * 100}%` }}>
            {hour}:00
          </span>
        ))}
      </div>
      <div
        className="carpet-plot"
        role="img"
        tabIndex={0}
        aria-label={`Your consumption: ${plural(days, "day")} in columns, the hours in rows, ${kwh(total)} in all. The arrow keys read one half-hour at a time.`}
        style={{ height: HEIGHT }}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setCell(undefined)}
        onKeyDown={step}
      >
        <canvas ref={canvas} width={days} height={ROWS} />
        <svg viewBox={`0 0 ${days} 1440`} preserveAspectRatio="none" aria-hidden="true">
          {lines.map(({ from, to, minute }) => (
            <line key={`${from}-${minute}`} x1={from} x2={to} y1={minute} y2={minute} />
          ))}
        </svg>
        {cell && (
          <span
            className="carpet-cursor"
            style={{
              left: `${((cell.column + 0.5) / days) * 100}%`,
              top: `${((cell.row + 0.5) / ROWS) * 100}%`,
            }}
          />
        )}
      </div>
      <svg
        className="carpet-days"
        viewBox={`0 0 ${days} 1`}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {curve.days.map(({ date }, index) => (
          <rect key={date} x={index} width={1.02} height={1} className={colours(date) ?? "none"} />
        ))}
      </svg>
      <div className="carpet-months" aria-hidden="true">
        {months.map(({ index, date }) => (
          <span key={date} style={{ left: `${(index / days) * 100}%` }}>
            {new Date(`${date}T00:00:00Z`).toLocaleDateString("en-GB", {
              month: "narrow",
              timeZone: "UTC",
            })}
          </span>
        ))}
      </div>
      <p className="carpet-read" aria-live="polite">
        {text}
      </p>
      <figcaption>
        <span className="key heat" /> from 0 to{" "}
        {((top * 2) / 1000).toLocaleString("en-GB", { maximumFractionDigits: 1 })} kW
        <span className="key dashes" /> start and end of your off-peak hours
        <span className="key days" /> blue, white and red Tempo days
      </figcaption>
    </figure>
  );
}
