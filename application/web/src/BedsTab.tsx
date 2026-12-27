// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type CSSProperties, type ReactNode, useState } from "react";

import type { Piece, Result } from "./client";
import { type Axis, axisOf, span } from "./axis";
import { clashes } from "./clashes";
import { Months } from "./Track";
import { Tag } from "./ui";
import type { Workshop } from "./usePlan";
import { addWeeks, between, named, short } from "./weeks";
import { count, CROPS, type Names } from "./words";

/** The quarters that touch each other are one block: 0, 1, 3 are two. */
function blocks(quarters: number[]): { from: number; size: number }[] {
  const found: { from: number; size: number }[] = [];
  for (const quarter of [...quarters].sort()) {
    const last = found.at(-1);
    if (last && last.from + last.size === quarter) {
      last.size += 1;
    } else {
      found.push({ from: quarter, size: 1 });
    }
  }
  return found;
}

function lanes({ from, size }: { from: number; size: number }): CSSProperties {
  return { top: `${from * 25}%`, height: `${size * 25}%` };
}

/** A button that opens the planting, or a plain block on the printed sheet. */
function Stay({
  piece,
  label,
  style,
  onOpen,
  children,
}: {
  piece: Piece;
  label: string;
  style: CSSProperties;
  onOpen?: (key: string) => void;
  children: ReactNode;
}) {
  const look = { className: `stay ${piece.state}`, title: label, style };
  return onOpen ? (
    <button type="button" aria-label={label} {...look} onClick={() => onOpen(piece.planting)}>
      {children}
    </button>
  ) : (
    <span {...look}>{children}</span>
  );
}

function PieceBlocks({
  piece,
  axis,
  names,
  onOpen,
}: {
  piece: Piece;
  axis: Axis;
  names: Names;
  onOpen?: (key: string) => void;
}) {
  const line = piece.planting.split("-")[0] ?? "";
  const crop = names.crop(line);
  const hue = CROPS[crop]?.hue ?? 0;
  const refused = piece.state === "no_room" || piece.state === "too_late";
  const waits = piece.start > piece.wanted;
  const label = `${names.planting(piece.planting)}, bed ${piece.bed}, from ${named(piece.start)} to ${named(piece.free ?? piece.start)}`;
  return blocks(piece.quarters).map((block) => (
    <span key={block.from} className="block">
      {(waits || refused) && (
        <span
          className="twice"
          title={`Booked twice: ${names.planting(piece.planting)} waits`}
          style={{
            ...span(
              axis,
              piece.wanted,
              refused ? addWeeks(piece.wanted, 2) : addWeeks(piece.start, -1),
            ),
            ...lanes(block),
          }}
        />
      )}
      {!refused && piece.free && piece.free >= piece.start && (
        <Stay
          piece={piece}
          label={label}
          style={{ "--hue": hue, ...span(axis, piece.start, piece.free), ...lanes(block) }}
          onOpen={onOpen}
        >
          <Tag crop={crop} />
          {block.size > 1 && between(piece.start, piece.free) > 5 && (
            <span>{names.line(line)}</span>
          )}
        </Stay>
      )}
    </span>
  ));
}

/** Every bed in a row, every week in a column. */
export function BedMap({
  pieces,
  names,
  farm,
  now,
  onOpen,
}: {
  pieces: Piece[];
  names: Names;
  farm: { beds: number; tunnel_beds: number };
  now: string;
  onOpen?: (key: string) => void;
}) {
  const axis = axisOf(pieces.flatMap((one) => [one.wanted, one.free ?? one.wanted]));
  const rows = [
    ...Array.from({ length: farm.beds }, (_, index) => String(index + 1)),
    ...Array.from({ length: farm.tunnel_beds }, (_, index) => `T${index + 1}`),
  ];
  return (
    <div className="map-scroll" tabIndex={onOpen ? undefined : 0}>
      <div className="map" style={{ "--weeks": axis.count }}>
        <div className="row head">
          <span className="bed" />
          <Months axis={axis} now={now} />
        </div>
        {rows.map((bed) => (
          <div className="row" key={bed}>
            <span className="bed">{bed}</span>
            <div className="lane">
              {pieces
                .filter((piece) => piece.bed === bed)
                .map((piece) => (
                  <PieceBlocks
                    key={`${piece.planting} ${piece.start} ${piece.quarters.join()}`}
                    piece={piece}
                    axis={axis}
                    names={names}
                    onOpen={onOpen}
                  />
                ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function Clashes({ pieces, names }: { pieces: Piece[]; names: Names }) {
  const found = clashes(pieces);
  if (found.length === 0) {
    return <p className="calm">No bed is booked twice.</p>;
  }
  const total = new Set(found.flatMap((one) => one.beds)).size;
  return (
    <>
      <h3>{count(total, "bed booked twice", "beds booked twice")}</h3>
      <ul className="clashes">
        {found.map((one) => (
          <li key={`${one.planting} ${one.by} ${one.start} ${one.refused}`}>
            <strong>
              Bed{one.beds.length > 1 && "s"} {one.beds.join(", ")}
            </strong>
            : {names.planting(one.planting)} wants it from {short(one.wanted)}, but{" "}
            {names.planting(one.by)} is still there.{" "}
            {one.refused
              ? "It is never free for long enough afterwards: this part is not planted."
              : `It waits until ${named(one.start)}.`}
          </li>
        ))}
      </ul>
    </>
  );
}

function Load({ result, farm }: { result: Result; farm: Workshop["plan"]["farm"] }) {
  const over = result.load.filter((one) => one.open > farm.beds * 4);
  if (over.length === 0) {
    return null;
  }
  const [first, last] = [over[0]?.week ?? "", over.at(-1)?.week ?? ""];
  return (
    <p>
      From {named(first)} to {named(last)}, the promise needs more than your {farm.beds} beds
      outside. Three ways out: promise less, move a vegetable, or add beds.
    </p>
  );
}

export function BedsTab({
  workshop,
  names,
  onOpen,
}: {
  workshop: Workshop;
  names: Names;
  onOpen: (key: string) => void;
}) {
  const { result, plan } = workshop.view;
  const [actual, setActual] = useState(plan.changes.some((one) => one.kind !== "place"));
  const pieces = actual ? result.actual : result.planned;
  if (pieces.length === 0) {
    return <p>Nothing to place: promise a vegetable first.</p>;
  }
  return (
    <section>
      <div className="heading">
        <h2>The beds</h2>
        <div className="choice" role="group" aria-label="What is shown">
          <button type="button" aria-pressed={!actual} onClick={() => setActual(false)}>
            The plan
          </button>
          <button type="button" aria-pressed={actual} onClick={() => setActual(true)}>
            The real season
          </button>
        </div>
      </div>
      <Load result={result} farm={plan.farm} />
      <Clashes pieces={pieces} names={names} />
      <p className="legend">
        One line for each bed, cut in four quarters. <i className="key twice-key" /> waiting: the
        bed is already taken.
      </p>
      <BedMap pieces={pieces} names={names} farm={plan.farm} now={result.now} onOpen={onOpen} />
    </section>
  );
}
