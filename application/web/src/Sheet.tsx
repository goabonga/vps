// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useRef } from "react";

import type { Report, Spot } from "./client";
import { type Face, type Mark, marksOf, placeOf } from "./marks";

/** One sheet with two faces: the page, and what machines read. It turns over. */
export function Sheet({
  report,
  face,
  onTurn,
  selected,
  onSelect,
}: {
  report: Report;
  face: Face;
  onTurn: (face: Face) => void;
  selected: number;
  onSelect: (index: number) => void;
}) {
  const hasRecto = report.pages.length > 0;
  const sheet = useRef<HTMLElement>(null);
  useEffect(() => {
    // Only the sheet moves, never the page that is being read.
    const box = sheet.current;
    const place = box?.querySelector<HTMLElement>(".face .selected");
    if (box && place && box.scrollHeight > box.clientHeight) {
      const top = place.getBoundingClientRect().top - box.getBoundingClientRect().top;
      box.scrollTop += top - box.clientHeight / 2;
    }
  }, [face, selected]);

  return (
    <section className="sheet" aria-label="The invoice" ref={sheet}>
      {hasRecto && (
        <div className="turn" role="group" aria-label="Face shown">
          <button type="button" aria-pressed={face === "recto"} onClick={() => onTurn("recto")}>
            Recto: the PDF
          </button>
          <button type="button" aria-pressed={face === "verso"} onClick={() => onTurn("verso")}>
            Verso: the XML
          </button>
        </div>
      )}
      <div key={face} className="face">
        {face === "recto" ? (
          <Recto report={report} selected={selected} onSelect={onSelect} />
        ) : (
          <Verso report={report} selected={selected} onSelect={onSelect} />
        )}
      </div>
    </section>
  );
}

interface FaceProps {
  report: Report;
  selected: number;
  onSelect: (index: number) => void;
}

function Recto({ report, selected, onSelect }: FaceProps) {
  const marks = report.faults.flatMap((fault, index) => {
    const seen = placeOf(report, index);
    // One mark for each place: the first fault is the worst.
    const first = report.faults.findIndex((one) => one.spots[0]?.term === fault.spots[0]?.term);
    return seen && first === index ? [{ fault, index, seen }] : [];
  });
  return (
    <>
      {report.pages.map((page, number) => (
        <div key={number} className="page" style={{ aspectRatio: page.ratio }}>
          <img src={page.image} alt={`Page ${number + 1} of the PDF`} />
          {marks
            .filter(({ seen }) => seen.page === number)
            .map(({ fault, index, seen }) => (
              <button
                key={index}
                type="button"
                className={`mark ${fault.level}${selected === index ? " selected" : ""}`}
                style={{
                  left: `${seen.box.left * 100}%`,
                  top: `${seen.box.top * 100}%`,
                  width: `${seen.box.width * 100}%`,
                  height: `${seen.box.height * 100}%`,
                }}
                aria-label={`Correction ${index + 1}: ${fault.title}`}
                onClick={() => {
                  onSelect(index);
                  document
                    .getElementById(`fault-${index + 1}`)
                    ?.scrollIntoView({ block: "nearest" });
                }}
              >
                <span aria-hidden="true">{index + 1}</span>
              </button>
            ))}
        </div>
      ))}
      {report.page_count > report.pages.length && (
        <p className="quiet">
          The PDF has {report.page_count} pages. Only the first {report.pages.length} are shown, and
          the text of the first 10 is read.
        </p>
      )}
    </>
  );
}

function Verso({ report, selected, onSelect }: FaceProps) {
  const marks = marksOf(report.faults);
  const chosen = new Set(report.faults[selected]?.spots.map((spot) => spot.path));
  const more = report.line_count - report.verso.filter((one) => /^Line /.test(one.title)).length;
  return (
    <div className="carbon">
      {report.verso.map((group, index) => (
        <dl key={index}>
          <dt className="group">{group.title}</dt>
          {group.fields.map((spot, position) => (
            <Field
              key={position}
              spot={spot}
              mark={marks.get(spot.path)}
              chosen={chosen.has(spot.path)}
              onSelect={onSelect}
            />
          ))}
        </dl>
      ))}
      {more > 0 && <p>And {more} more lines, checked but not shown.</p>}
    </div>
  );
}

function Field({
  spot,
  mark,
  chosen,
  onSelect,
}: {
  spot: Spot;
  mark: Mark | undefined;
  chosen: boolean;
  onSelect: (index: number) => void;
}) {
  return (
    <dd className={`${mark?.level ?? ""}${chosen ? " selected" : ""}`}>
      <span className="name">{spot.name}</span>
      <span className="value">{spot.value || <i>absent</i>}</span>
      {mark ? (
        <button
          type="button"
          className="number"
          aria-label={`Correction ${mark.number}`}
          onClick={() => onSelect(mark.number - 1)}
        >
          {mark.number}
        </button>
      ) : (
        <span className="term">{spot.term}</span>
      )}
    </dd>
  );
}
