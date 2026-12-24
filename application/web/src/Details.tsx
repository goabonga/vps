// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { useId, useState } from "react";

import { ConclusionText, Explained, NameAndLimit } from "./Card";
import type { Conclusion, Episode, Sheet, Substance } from "./client";
import { Name, Official, Result } from "./Names";
import { Timeline } from "./Timeline";
import {
  exceeded,
  longDay,
  nameOf,
  placeOf,
  plural,
  shortDay,
  shortPlace,
  story,
  threshold,
} from "./words";

const SHOWN = 60;
const EVENTS = 12;

function Exceedances({ sheet, kind }: { sheet: Sheet; kind: Episode["threshold"] }) {
  const found = exceeded(sheet, kind);
  // One block for a substance at a point, whose episodes share a chart.
  const blocks = new Map<string, typeof found>();
  for (const one of found) {
    const key = `${one.substance.code} ${one.episode.point}`;
    blocks.set(key, [...(blocks.get(key) ?? []), one]);
  }
  return [...blocks.entries()].map(([key, episodes]) => {
    const { substance, episode } = episodes[0]!;
    return (
      <section key={key} className={`block block-${kind}`}>
        <h3>
          <NameAndLimit substance={substance} kind={kind} />
        </h3>
        <p className="place">Sampled {placeOf(sheet.points, episode.point)}.</p>
        {episodes.slice(0, 3).map(({ episode }) => (
          <p key={episode.first}>{story(episode, substance.unit, sheet)}</p>
        ))}
        {episodes.length > 3 && (
          <p>And {plural(episodes.length - 3, "other episode")} in the year.</p>
        )}
        <Timeline substance={substance} point={episode.point} kind={kind} />
      </section>
    );
  });
}

interface Moved {
  day: string;
  substance: Substance;
  text: string;
}

/** What a substance did at a point. One that keeps crossing a reference takes a single line. */
function moves(
  substance: Substance,
  place: string,
  kind: Episode["threshold"],
  episodes: Episode[],
): Moved[] {
  const last = episodes.at(-1);
  if (kind === "reference" && episodes.length > 1 && last) {
    const text = `outside the reference ${episodes.length} times, ${place}, between ${longDay(episodes[0]!.first)} and ${longDay(last.last)}.`;
    return [{ day: last.last, substance, text }];
  }
  return episodes.flatMap((episode) => {
    const start = {
      day: episode.first,
      substance,
      text: `the ${kind} is no longer met, ${place}.`,
    };
    const end = `the ${kind} is met again, ${place}.`;
    return episode.back ? [start, { day: episode.back, substance, text: end }] : [start];
  });
}

/** What moved in the period, from the most recent: a result, or the threshold itself. */
function events(sheet: Sheet): Moved[] {
  return sheet.substances
    .flatMap((substance) => {
      const recent = substance.episodes.filter((episode) => episode.last >= sheet.first);
      const moved = sheet.points.flatMap((point) =>
        (["limit", "reference"] as const).flatMap((kind) =>
          moves(
            substance,
            shortPlace(sheet.points, point.id),
            kind,
            recent.filter((one) => one.point === point.id && one.threshold === kind),
          ),
        ),
      );
      const changed = substance.changes.map((change) => ({
        day: change.day,
        substance,
        text: `the ${change.threshold} itself goes from ${threshold(change.before)} to ${threshold(change.after)}, ${shortPlace(sheet.points, change.point)}. The water may not have changed.`,
      }));
      return [...moved, ...changed];
    })
    .filter((event) => event.day >= sheet.first)
    .sort((a, b) => b.day.localeCompare(a.day))
    .slice(0, EVENTS);
}

function Changes({ sheet }: { sheet: Sheet }) {
  const found = events(sheet);
  return (
    <section>
      <h2>What changed in the year</h2>
      {found.length ? (
        <ol className="events">
          {found.map((event, index) => (
            <li key={index}>
              <time dateTime={event.day}>{longDay(event.day)}</time>{" "}
              <span>
                <Name substance={event.substance} />: {event.text}
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <p>No published result went outside a limit or a reference, and no threshold changed.</p>
      )}
    </section>
  );
}

function Undecided({ sheet }: { sheet: Sheet }) {
  const found = sheet.substances.flatMap((substance) => {
    const reading = substance.readings.find((one) => one.limit === "undecided");
    return reading ? [{ substance, reading }] : [];
  });
  if (!found.length) {
    return null;
  }
  return (
    <section>
      <h2>What the analyses cannot tell</h2>
      <p>
        For {plural(found.length, "substance")}, the laboratory answered “less than” a threshold
        that is higher than the limit, or did not give this threshold. So the published result
        cannot tell whether the limit is met, even if the bulletin concludes that it is.
      </p>
      <details>
        <summary>See these substances</summary>
        <ul className="columns">
          {found.map(({ substance, reading }) => (
            <li key={substance.code}>
              <Name substance={substance} />: <Result reading={reading} unit={substance.unit} />,
              for a limit of {threshold(substance.limit)}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function Sample({ sample, sheet }: { sample: Conclusion; sheet: Sheet }) {
  const out = sample.flags.slice(0, 2).some((flag) => flag === "N" || flag === "D");
  return (
    <li className={out ? "sample sample-out" : "sample"}>
      <p>
        <strong>{longDay(sample.day)}</strong>, {placeOf(sheet.points, sample.point)}
        {sample.town && ` (${sample.town})`}. {plural(sample.measures, "measurement")}.
      </p>
      <ConclusionText text={sample.text} />
      <Explained conclusion={sample} />
    </li>
  );
}

function Samples({ sheet }: { sheet: Sheet }) {
  const [all, setAll] = useState(false);
  const shown = all ? sheet.conclusions : sheet.conclusions.slice(0, 5);
  return (
    <section>
      <h2>The official conclusions, word for word</h2>
      <p>
        They are in French, as published, with their breaks in the middle of words.
        {sheet.conclusions.length < sheet.samples &&
          ` ${sheet.conclusions.length} samples of ${sheet.samples}: the ones outside the limits first, then the most recent.`}
      </p>
      <ol className="samples">
        {shown.map((sample) => (
          <Sample key={sample.id} sample={sample} sheet={sheet} />
        ))}
      </ol>
      {!all && sheet.conclusions.length > shown.length && (
        <button type="button" onClick={() => setAll(true)}>
          See the {sheet.conclusions.length} conclusions
        </button>
      )}
    </section>
  );
}

const VERDICT = {
  above: "▲ exceeded",
  within: "met",
  undecided: "? cannot be told",
  none: "",
};

function Everything({ sheet }: { sheet: Sheet }) {
  const id = useId();
  const [text, setText] = useState("");
  const plain = (value: string) => value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const rows = sheet.substances
    .filter((substance) =>
      plain(`${nameOf(substance)} ${substance.name}`).includes(plain(text.trim())),
    )
    .flatMap((substance) => substance.readings.map((reading) => ({ substance, reading })));
  return (
    <section>
      <h2>All that was looked for: {plural(sheet.substances.length, "different measurement")}</h2>
      <details>
        <summary>Search the list</summary>
        <label htmlFor={id}>Name of the substance, in English or in French</label>
        <input
          id={id}
          type="search"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <p role="status">
          {rows.length
            ? `${plural(rows.length, "line")}${rows.length > SHOWN ? `, the first ${SHOWN} are shown` : ""}.`
            : "Nothing by this name: this substance was not looked for in the period, or it is published under another name."}
        </p>
        <div className="scroll" tabIndex={0} role="region" aria-label="Last results">
          <table>
            <thead>
              <tr>
                <th scope="col">Substance</th>
                <th scope="col">Last result</th>
                <th scope="col">Limit</th>
                <th scope="col">Reference</th>
                <th scope="col">Date and place</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, SHOWN).map(({ substance, reading }) => (
                <tr key={`${substance.code} ${reading.point}`}>
                  <th scope="row">
                    <Name substance={substance} /> <Official substance={substance} />
                  </th>
                  <td>
                    <Result reading={reading} unit={substance.unit} />
                  </td>
                  <td>
                    {substance.limit
                      ? `${threshold(substance.limit)} ${VERDICT[reading.limit]}`
                      : "none"}
                  </td>
                  <td>
                    {substance.reference
                      ? `${threshold(substance.reference)} ${VERDICT[reading.reference]}`
                      : "none"}
                  </td>
                  <td>
                    {shortDay(reading.day)}, {shortPlace(sheet.points, reading.point)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

/** What the card has no room for. */
export function Details({ sheet }: { sheet: Sheet }) {
  const limits = exceeded(sheet, "limit").length;
  const references = exceeded(sheet, "reference").length;
  return (
    <>
      <Changes sheet={sheet} />
      {limits > 0 && (
        <section>
          <h2>The limits exceeded, and since when</h2>
          <p>
            A <strong>quality limit</strong> is an obligation: the operator must act to meet it.
            Exceeding it makes the water “non-compliant”, which is not enough to say whether it can
            be drunk: the regional health agency decides that.
          </p>
          <Exceedances sheet={sheet} kind="limit" />
        </section>
      )}
      {references > 0 && (
        <section>
          <h2>The references that were not met</h2>
          <p>
            A <strong>quality reference</strong> is not a limit. It is a sign of how well the
            treatment and the pipes work, or of comfort: missing it does not mean that a limit is
            exceeded.
          </p>
          <Exceedances sheet={sheet} kind="reference" />
        </section>
      )}
      <Undecided sheet={sheet} />
      <Samples sheet={sheet} />
      <Everything sheet={sheet} />
      <section>
        <h2>Where the water is sampled</h2>
        <ul>
          {sheet.points.map((point) => (
            <li key={point.id}>
              {point.id ? placeOf(sheet.points, point.id) : "in the network itself"}:{" "}
              {plural(point.samples, "sample")}, the last on {longDay(point.last)}
            </li>
          ))}
        </ul>
        <p>
          Many substances are only looked for upstream, before the waters mix: an excess at a plant
          that gives a small part of the water is not the value at the tap, nor the other way round.
        </p>
      </section>
    </>
  );
}
