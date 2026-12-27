// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import type { Conclusion, Sheet, SheetAnswer, Substance, TownAnswer, Watched } from "./client";
import { Gauge } from "./Gauge";
import { Name, Official, Result } from "./Names";
import {
  age,
  daysSince,
  exceeded,
  headline,
  heaviest,
  longDay,
  MENTIONS,
  placeOf,
  plural,
  shortPlace,
  story,
  threshold,
  WATCHED,
} from "./words";

const VERDICT = {
  above: "▲ above the limit",
  within: "within the limit",
  undecided: "? cannot be told",
  none: "no limit is set",
};

function WatchedRow({ watched, sheet }: { watched: Watched; sheet: Sheet }) {
  const known = WATCHED[watched.key];
  const substance = sheet.substances.find((one) => one.code === watched.code);
  const reading = heaviest(substance?.readings ?? []);
  const name = (
    <th scope="row">
      {known?.name ?? watched.key} <small>{known?.what}</small>
    </th>
  );
  if (!substance || !reading) {
    return (
      <tr className="unsearched">
        {name}
        <td className="gauge-cell">
          <Gauge reading={null} bound={null} />
        </td>
        <td>
          <strong>Not looked for</strong>{" "}
          <small>
            in the period.{" "}
            {watched.older ? (
              <>
                Before: <Result reading={watched.older} unit={watched.unit} />, on{" "}
                {longDay(watched.older.day)}.
              </>
            ) : (
              `No result found since ${longDay(sheet.searched_from)}.`
            )}
          </small>
        </td>
      </tr>
    );
  }
  const others = substance.readings.length - 1;
  return (
    <tr className={`verdict-${reading.limit}`}>
      {name}
      <td className="gauge-cell">
        <Gauge reading={reading} bound={substance.limit_bound} />
      </td>
      <td>
        <strong>
          <Result reading={reading} unit={substance.unit} />
        </strong>{" "}
        <small>
          <span className="verdict">{VERDICT[reading.limit]}</span>
          {substance.limit && ` (${threshold(substance.limit)})`}, on {longDay(reading.day)},{" "}
          {shortPlace(sheet.points, reading.point)}
          {others > 0 && `, the highest of the last results of ${others + 1} points`}.
        </small>
      </td>
    </tr>
  );
}

export function NameAndLimit({
  substance,
  kind,
}: {
  substance: Substance;
  kind: "limit" | "reference";
}) {
  return (
    <>
      <Name substance={substance} />{" "}
      <small>
        {kind}: {threshold(substance[kind])}
      </small>{" "}
      <Official substance={substance} />
    </>
  );
}

const SAID: Record<string, string> = {
  C: "met",
  N: "not met",
  D: "not met, under a derogation",
  S: "not checked",
};
const CHECKED = [
  "limits on bacteria",
  "limits on chemistry",
  "references on bacteria",
  "references on chemistry",
];

/** What a sample means, from its official flags and the words of its conclusion. */
export function Explained({ conclusion }: { conclusion: Conclusion }) {
  const about = conclusion.mentions.map((one) => MENTIONS[one] ?? one).join("; ");
  return (
    <p className="explained">
      <strong>In English, not the official text.</strong> Official flags:{" "}
      {CHECKED.map(
        (name, index) => `${name}: ${SAID[conclusion.flags[index] ?? ""] ?? "not given"}`,
      ).join("; ")}
      .
      {about &&
        ` Its words are about: ${about}. They may give an advice, but also a condition that is not reached, or a measure that is over: only the French text tells.`}
    </p>
  );
}

/** The text of a conclusion, as published. */
export function ConclusionText({ text }: { text: string }) {
  return text ? <blockquote lang="fr">{text}</blockquote> : <p>No conclusion was published.</p>;
}

/** An official conclusion, word for word. usage: it says who may use the water, or for what. */
function Quote({
  conclusion,
  sheet,
  usage,
}: {
  conclusion: Conclusion;
  sheet: Sheet;
  usage: boolean;
}) {
  const latest = conclusion.id === sheet.conclusions[0]?.id;
  return (
    <figure className={usage ? "quote quote-usage" : "quote"}>
      {usage && (
        <p className="usage">
          To read in full: this official conclusion speaks of the use of the water.{" "}
          {latest
            ? "It is the most recent one."
            : "It is not the most recent one: the town hall knows whether it still holds."}
        </p>
      )}
      <ConclusionText text={conclusion.text} />
      <Explained conclusion={conclusion} />
      <figcaption>
        Official conclusion, in French, of the sample of {longDay(conclusion.day)},{" "}
        {placeOf(sheet.points, conclusion.point)}, copied as it is. It only covers what was looked
        for that day: {plural(conclusion.measures, "measurement")}.
      </figcaption>
    </figure>
  );
}

/** The part of the sheet that prints on a page and that another site embeds. */
export function Card({
  town,
  answer,
  sheet,
}: {
  town: TownAnswer;
  answer: SheetAnswer;
  sheet: Sheet;
}) {
  const first = headline(sheet);
  const limits = exceeded(sheet, "limit");
  const last = sheet.conclusions[0];
  const network = town.networks?.find((one) => one.code === sheet.code);
  const several = (town.networks?.length ?? 0) > 1;
  return (
    <article className="card">
      <header>
        <p className="kicker">
          {answer.example ? "Invented example" : "Tap water"} · network{" "}
          {sheet.name || network?.name}
        </p>
        <h1>
          {town.name}
          {town.department && <span className="department"> ({town.department})</span>}
        </h1>
        {several && (
          <p className="scope">
            {network?.districts.length
              ? `This sheet is only about: ${network.districts.join(", ")}.`
              : "This sheet is only about a part of the town."}{" "}
            The rest is on another network, which has its own sheet.
          </p>
        )}
        <p className={daysSince(sheet.last) > 120 ? "date date-old" : "date"}>
          Last published sample: <strong>{longDay(sheet.last)}</strong>, {age(sheet.last)}
        </p>
      </header>

      <section className={`headline headline-${first.tone}`}>
        <h2>{first.title}</h2>
        <p>{first.detail}</p>
        {limits.length > 0 && (
          <ul>
            {limits.slice(0, 4).map(({ substance, episode }, index) => (
              <li key={index}>
                <strong>
                  <Name substance={substance} />
                </strong>
                , {placeOf(sheet.points, episode.point)}. {story(episode, substance.unit, sheet)}
              </li>
            ))}
            {limits.length > 4 && <li>And {limits.length - 4} more, in the whole sheet.</li>}
          </ul>
        )}
      </section>

      {sheet.usage && sheet.usage.id !== last?.id && (
        <Quote conclusion={sheet.usage} sheet={sheet} usage />
      )}
      {last && <Quote conclusion={last} sheet={sheet} usage={sheet.usage?.id === last.id} />}

      <section>
        <h2>What people ask about most</h2>
        <p className="key">
          <span>
            <i className="gauge-sample" /> measured value
          </span>
          <span>
            <i className="gauge-sample gauge-unknown" /> too low to be measured: somewhere in the
            hatched part
          </span>
          <span>
            <i className="gauge-sample limit-sample" /> quality limit
          </span>
          <span>
            <i className="gauge-sample gauge-empty" /> not looked for
          </span>
        </p>
        <table className="watched">
          <thead className="hidden">
            <tr>
              <th scope="col">Substance</th>
              <th scope="col">Gauge</th>
              <th scope="col">Last result</th>
            </tr>
          </thead>
          <tbody>
            {sheet.watched.map((watched) => (
              <WatchedRow key={watched.key} watched={watched} sheet={sheet} />
            ))}
          </tbody>
        </table>
      </section>

      <footer>
        {answer.example ? (
          <p>The town, its networks and its results are invented, to show the sheet.</p>
        ) : (
          <p>
            Source: sanitary control of the French ministry of health, through Hub'Eau (Licence
            Ouverte 2.0)
            {answer.fetched_at && `, read on ${longDay(answer.fetched_at)}`}. Laid out by Carafe, a
            site independent of the administration.
          </p>
        )}
        <p>
          This sheet is neither health advice nor the official bulletin. For a restriction, only the
          instructions of the town hall, of the operator and of the regional health agency count.
        </p>
      </footer>
    </article>
  );
}
