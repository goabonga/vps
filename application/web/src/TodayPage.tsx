// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useRef, useState } from "react";

import { type Client, type Due, type Entry, type Log, type Part, PARTS } from "./client";
import { CoverageList } from "./CoverageList";
import { day, inDays, span, today } from "./format";
import { link } from "./route";
import { Field, Loaded } from "./ui";
import { useData } from "./useData";
import { DUE, PART, STATE, type State } from "./words";

function stateOf(entries: Entry[], part: Part): State {
  const own = entries.filter((entry) => entry.part === part);
  if (own.some((entry) => entry.kind === "work" && entry.guarantees_until.some((g) => g.runs))) {
    return "guarantee";
  }
  if (own.some((entry) => entry.kind === "contract" && entry.term.runs)) {
    return "contract";
  }
  return own.length ? "noted" : "empty";
}

function Answer({ client, secret, part }: { client: Client; secret: string; part: Part }) {
  const [on, setOn] = useState(today);
  const valid = on >= "1900-01-01" && on <= "2100-12-31";
  const read = useCallback(
    () => client.coverage(part, valid ? on : today()),
    [client, part, on, valid],
  );
  const data = useData(read);
  const answer = useRef<HTMLDivElement>(null);
  const known = data.value !== undefined;
  // On a phone, the house fills the screen: the answer would come below it, unseen.
  useEffect(() => {
    if (known) {
      answer.current?.scrollIntoView?.({ block: "nearest" });
    }
  }, [known]);
  return (
    <div className="answer" aria-live="polite" ref={answer}>
      <h3>{PART[part]}: who to ask before paying</h3>
      <Field label="Fault seen on">
        {(props) => (
          <input
            {...props}
            type="date"
            value={on}
            min="1900-01-01"
            max="2100-12-31"
            onChange={(event) => setOn(event.target.value)}
          />
        )}
      </Field>
      <Loaded data={data}>
        {(coverage) => <CoverageList coverage={coverage} secret={secret} />}
      </Loaded>
    </div>
  );
}

function DueList({ items, log, secret }: { items: Due[]; log: Log; secret: string }) {
  const titles = new Map(log.entries.map((entry) => [entry.id, entry]));
  return (
    <ol className="due">
      {items.map((item) => {
        const entry = titles.get(item.entry)!;
        const late = item.days === null || (item.what === "check" && item.days < 0);
        const over = !late && item.days! < 0;
        const soon = !late && !over && item.days! <= 60;
        return (
          <li
            key={`${item.entry} ${item.what}`}
            className={late ? "late" : soon ? "soon" : undefined}
          >
            <span className="when">
              {item.on ? (
                <>
                  <time dateTime={item.on}>{day(item.on)}</time>
                  <em>{late ? `${span(item.days!)} late` : inDays(item.days!)}</em>
                </>
              ) : (
                <em>no trace</em>
              )}
            </span>
            <span className="what">
              <span>{DUE[item.what]}</span>
              <a href={link(secret, "entry", item.entry)}>{entry.title}</a>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function TodayPage({
  client,
  secret,
  log,
  editor,
}: {
  client: Client;
  secret: string;
  log: Log;
  editor: boolean;
}) {
  const [part, setPart] = useState<Part>();
  const near = log.due.filter((item) => item.days === null || item.days <= 366);
  const later = log.due.filter((item) => item.days !== null && item.days > 366);
  return (
    <div className="today">
      <section aria-labelledby="house">
        <h2 id="house">Something breaks? Touch the place.</h2>
        <div className="house">
          {PARTS.map((one) => {
            const state = stateOf(log.entries, one);
            return (
              <button
                key={one}
                type="button"
                className={`room ${one} ${state}`}
                aria-pressed={part === one}
                onClick={() => setPart(one)}
              >
                <span className="name">{PART[one]}</span>
                <span className="state">{STATE[state]}</span>
              </button>
            );
          })}
        </div>
        {part ? (
          <Answer key={part} client={client} secret={secret} part={part} />
        ) : (
          <p className="hint">
            The answer comes from the guarantees and the contracts noted in the timeline.
          </p>
        )}
      </section>
      <section aria-labelledby="due">
        <h2 id="due">What falls due</h2>
        {near.length ? (
          <DueList items={near} log={log} secret={secret} />
        ) : (
          <p className="nothing">Nothing falls due in the year to come.</p>
        )}
        {later.length > 0 && (
          <details>
            <summary>Later ({later.length})</summary>
            <DueList items={later} log={log} secret={secret} />
          </details>
        )}
        {editor && (
          <p className="actions">
            <a className="button" href={link(secret, "entry")}>
              Write down a paper of the box
            </a>
          </p>
        )}
      </section>
    </div>
  );
}
