// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { CSSProperties } from "react";

import { type Entry, type Log, PARTS } from "./client";
import { day, dayNumber } from "./format";
import { link } from "./route";
import { GUARANTEE, KIND, PART, startOf } from "./words";

/** What is drawn for an entry: bars between two days, and marks on one. */
function drawn(entry: Entry, today: string) {
  switch (entry.kind) {
    case "work":
      return {
        bars: entry.guarantees_until
          .map((one) => ({ from: entry.received_on, to: one.until, look: one.guarantee }))
          .reverse(),
        marks: [entry.received_on],
      };
    case "contract":
      return {
        bars: [{ from: entry.starts_on, to: entry.term.ends_on ?? today, look: "contract" }],
        marks: [],
      };
    case "check":
      return { bars: [], marks: [...entry.done_on, ...(entry.next_on ? [entry.next_on] : [])] };
    case "event":
      return { bars: [], marks: [entry.happened_on] };
  }
}

/** The same in words: the drawing is hidden from who cannot see it. */
function told(entry: Entry): string {
  switch (entry.kind) {
    case "work": {
      const last = entry.guarantees_until.filter((one) => one.runs).at(-1);
      const end = last ? `${GUARANTEE[last.guarantee]} before ${day(last.until)}.` : "";
      return `Accepted on ${day(entry.received_on)}. ${end || "No guarantee any more."}`;
    }
    case "contract":
      return entry.term.ends_on
        ? `Since ${day(entry.starts_on)}, ${entry.term.runs ? "until" : "ended on"} ${day(entry.term.ends_on)}.`
        : `Since ${day(entry.starts_on)}, with no known end.`;
    case "check":
      return entry.next_on
        ? `Last on ${day(entry.done_on.at(-1)!)}, next on ${day(entry.next_on)}.`
        : "Never noted.";
    case "event":
      return `On ${day(entry.happened_on)}.`;
  }
}

export function TimelinePage({
  log,
  secret,
  editor,
}: {
  log: Log;
  secret: string;
  editor: boolean;
}) {
  const days = log.entries.flatMap((entry) => {
    const { bars, marks } = drawn(entry, log.today);
    return [...bars.flatMap((bar) => [bar.from, bar.to]), ...marks];
  });
  const years = [...days, log.today].map((one) => Number(one.slice(0, 4)));
  const first = Math.min(...years);
  const last = Math.max(...years) + 1;
  const start = dayNumber(`${first}-01-01`);
  const length = dayNumber(`${last}-01-01`) - start;
  const at = (iso: string) => ((dayNumber(iso) - start) / length) * 100;
  const step = Math.max(1, Math.ceil((last - first) / 10));
  const ticks = Array.from(
    { length: Math.ceil((last - first) / step) },
    (_, index) => first + index * step,
  );
  const now: CSSProperties = { left: `${at(log.today)}%` };

  return (
    <section className="timeline" aria-labelledby="timeline">
      <h2 id="timeline">The timeline of the building</h2>
      {editor && (
        <p className="actions">
          <a className="button" href={link(secret, "entry")}>
            Write down a paper of the box
          </a>
        </p>
      )}
      {log.entries.length === 0 ? (
        <p className="nothing">
          Nothing yet. Start with the most expensive paper of the box: an invoice for a roof or a
          façade, less than ten years old.
        </p>
      ) : (
        <>
          <p className="legend" aria-hidden="true">
            <span className="completion">1 year</span>
            <span className="equipment">2 years</span>
            <span className="ten_year">10 years</span>
            <span className="contract">contract</span>
            <span className="mark">check, event</span>
            <span className="now">today</span>
          </p>
          <div className="axis" aria-hidden="true">
            <div className="track">
              {ticks.map((year) => (
                <span key={year} style={{ left: `${at(`${year}-01-01`)}%` }}>
                  {year}
                </span>
              ))}
              <i className="now" style={now} />
            </div>
          </div>
          {PARTS.map((part) => {
            const own = log.entries
              .filter((entry) => entry.part === part)
              .sort((a, b) => startOf(a).localeCompare(startOf(b)));
            return (
              own.length > 0 && (
                <section key={part} className="lane">
                  <h3>{PART[part]}</h3>
                  <ul>
                    {own.map((entry) => {
                      const { bars, marks } = drawn(entry, log.today);
                      return (
                        <li key={entry.id}>
                          <div className="about">
                            <a href={link(secret, "entry", entry.id)}>{entry.title}</a>
                            <small>
                              {KIND[entry.kind]}
                              {entry.company && `, ${entry.company}`}. {told(entry)}
                            </small>
                          </div>
                          <div className="track" aria-hidden="true">
                            {bars.map((bar) => (
                              <i
                                key={bar.look}
                                className={`bar ${bar.look}`}
                                style={{
                                  left: `${at(bar.from)}%`,
                                  width: `${at(bar.to) - at(bar.from)}%`,
                                }}
                              />
                            ))}
                            {marks.map((mark) => (
                              <i
                                key={mark}
                                className={mark > log.today ? "mark next" : "mark"}
                                style={{ left: `${at(mark)}%` }}
                              />
                            ))}
                            <i className="now" style={now} />
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )
            );
          })}
        </>
      )}
    </section>
  );
}
