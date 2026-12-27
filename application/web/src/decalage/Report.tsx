// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useMemo, useState } from "react";

import { type Settings, analyse } from "./analyse";
import { Carpet } from "./Carpet";
import { type Reference, coloursOf, keepSummary } from "./client";
import { CostBars, CostTable } from "./Costs";
import { type Curve, MIN_COMPLETE_DAYS } from "./curve";
import type { Habit } from "./habit";
import { Habits } from "./Habits";
import { Keep } from "./Keep";
import { PricesForm, SettingsForm } from "./Settings";
import { type Prices, evenShare } from "./tariff";
import { change, count, day, euro, kwh, percent, plural } from "./words";

const NIGHT = [{ from: 22 * 60, to: 6 * 60 }];

export interface Opened {
  curve: Curve;
  habits: Habit[];
  kva: number;
  demo: boolean;
  /** The files that could not be read, in words. */
  refused: string[];
}

export function Report({
  apiUrl,
  reference,
  opened: { curve, habits: first, kva, demo, refused },
  today,
  onClose,
}: {
  apiUrl: string;
  reference: Reference;
  opened: Opened;
  today: string;
  onClose: () => void;
}) {
  const [habits, setHabits] = useState(first);
  const [settings, setSettings] = useState<Settings>({
    kva,
    offPeak: { winter: NIGHT, summer: NIGHT },
  });
  const [split, setSplit] = useState(false);
  const [edits, setEdits] = useState<Prices>();
  const { grid, tempo } = reference;
  const colours = useMemo(() => coloursOf(tempo), [tempo]);
  const published = grid.powers.find((power) => power.kva === settings.kva)!;
  const prices = edits ?? published;
  const result = useMemo(
    () => analyse(curve, habits, settings, prices, edits !== undefined, reference),
    [curve, habits, settings, prices, edits, reference],
  );
  const { coverage, before, after, costs, error } = result;
  const known = coverage.measured + coverage.estimated;
  const share = evenShare(prices, before);
  const part = before.total ? before.off / before.total : 0;
  // The energy of the days is of no use without the hours of a few others.
  const unused =
    !coverage.estimated && curve.days.some((day) => !day.complete && day.total !== undefined);

  return (
    <>
      <section className="reading">
        <p className="back">
          <button type="button" className="quiet" onClick={onClose}>
            ← Other files
          </button>
        </p>
        <h1>
          {kwh(before.total)} from {day(coverage.first)} to {day(coverage.last)}
        </h1>
        {demo && <p className="note">An invented home, to try the page. No real meter.</p>}
        {refused.length > 0 && (
          <div className="note warn" role="alert">
            <p>{plural(refused.length, "file")} left aside:</p>
            <ul>
              {refused.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          </div>
        )}
        <Carpet curve={curve} offPeak={settings.offPeak} colours={colours} />
        <dl className="facts">
          <div>
            <dt>Measured</dt>
            <dd>{percent(coverage.measured / coverage.slots)}</dd>
          </div>
          <div>
            <dt>Estimated from the total of the day</dt>
            <dd>{percent(coverage.estimated / coverage.slots)}</dd>
          </div>
          <div>
            <dt>Unknown, left out</dt>
            <dd>{coverage.missing ? plural(coverage.missing, "half-hour") : "nothing"}</dd>
          </div>
          <div>
            <dt>Red days of the period</dt>
            <dd>{result.redDays}</dd>
          </div>
        </dl>
        {error?.dual != null && (
          <p className="note">
            To check the estimate, the page hid the hours of the measured days and estimated them
            from weeks that are far away. The difference is {percent(Math.abs(error.dual))} with{" "}
            <span lang="fr">Heures creuses</span>
            {error.tempo != null && ` and ${percent(Math.abs(error.tempo))} with Tempo`}.
          </p>
        )}
        {unused && (
          <p className="note warn">
            The daily energy is not used yet: it takes at least {MIN_COMPLETE_DAYS} complete days of
            the load curve to know at what hours you use electricity.
          </p>
        )}
        {coverage.slots < 350 * 48 && (
          <p className="note warn">
            This is not a year. Tempo depends on the 22 red days between November and March: without
            the winter, these amounts do not judge it.
          </p>
        )}
        {known > before.slots && (
          <p className="note">
            {plural(known - before.slots, "half-hour")} without a known Tempo colour, left out of
            every tariff.
          </p>
        )}
        {curve.conflicts > 0 && (
          <p className="note warn">
            {plural(curve.conflicts, "half-hour differs", "half-hours differ")} from one file to
            another. The last file wins.
          </p>
        )}
        {curve.drift !== undefined && Math.abs(curve.drift) > 0.02 && (
          <p className="note warn">
            The load curve and the daily energy differ by {percent(Math.abs(curve.drift))} on the
            same days. Do they come from the same meter?
          </p>
        )}
      </section>

      <section>
        <h2>Your contract</h2>
        <p>
          Your off-peak hours (<span lang="fr">heures creuses</span>) are written on your bill and
          in your Enedis account. Many change between the end of 2025 and the end of 2027.
        </p>
        <SettingsForm
          grid={grid}
          values={settings}
          split={split}
          onSplit={setSplit}
          onChange={(next) => {
            if (next.kva !== settings.kva) setEdits(undefined);
            setSettings(next);
          }}
        />
      </section>

      <section>
        <h2>Move a habit</h2>
        <p>
          Say what runs, and when. Each day, the page looks for this energy in your curve around the
          given hour, and only moves what it finds. The amounts are for the period shown, each habit
          being moved alone.
        </p>
        <Habits
          effects={result.effects}
          curve={curve}
          target={settings.offPeak.winter[0]?.from ?? 0}
          onChange={setHabits}
        />
        {result.overloads > 0 && (
          <p className="note warn" role="status">
            Together, these moves exceed {settings.kva} kVA during{" "}
            {plural(result.overloads, "half-hour")}: the meter would cut the power. Spread them out.
          </p>
        )}
      </section>

      <section>
        <h2>What each tariff would have cost</h2>
        <p>
          The same energy, at the prices in force since {day(grid.applies_from)}
          {edits ? ", which you changed" : ""}, subscription included.
        </p>
        <CostBars before={costs.before} after={costs.after} moved={habits.length > 0} />
        {share !== null && (
          <p>
            You use {percent(part)} of your energy in off-peak hours
            {habits.length > 0 &&
              `, and ${percent(after.total ? after.off / after.total : 0)} after`}
            . At these prices, <span lang="fr">Heures creuses</span> costs as much as Base at{" "}
            {percent(share)}.
          </p>
        )}
        {published.base && settings.kva >= 9 && (
          <p className="note">
            Above 6 kVA, the option Base of the regulated tariff no longer takes new contracts.
          </p>
        )}
        <details>
          <summary>Count it again by hand</summary>
          <CostTable
            label="The details of the count"
            prices={prices}
            energies={before}
            costs={costs.before}
          />
          {habits.length > 0 && (
            <>
              <h3>With the habits moved</h3>
              <CostTable
                label="The details with the habits moved"
                prices={prices}
                energies={after}
                costs={costs.after}
              />
            </>
          )}
        </details>
      </section>

      <section>
        <h2>The prices</h2>
        <p>Correct them to try another offer built the same way.</p>
        <PricesForm
          grid={grid}
          prices={prices}
          edited={edits !== undefined}
          onChange={({ base, dual, tempo: days }) => setEdits({ base, dual, tempo: days })}
          onReset={() => setEdits(undefined)}
          today={today}
        />
      </section>

      <section className="keep">
        <h2>Keep this summary</h2>
        <p>
          To show it, or to compare it with the next prices. The server keeps the energy of each
          month by tariff period, the prices, your power, your off-peak hours and the habits that
          you described. Your curve stays here.
        </p>
        {/* A change makes another summary: the link of the previous one says nothing of it. */}
        <Keep
          key={JSON.stringify([habits, settings, prices])}
          onKeep={() => keepSummary(apiUrl, result.summary)}
        />
      </section>

      <section className="limits">
        <h2>What this page does not know</h2>
        <ul>
          <li>
            It replays the past at the prices of today. It predicts neither the next winter, nor the
            prices, nor the red days to come.
          </li>
          <li>
            The meter only knows the sum of the appliances. An oven at the same hour may pass for a
            washing machine.
          </li>
          <li>
            A half-hour is an average: a shorter peak of power does not show. If your off-peak hours
            start in the middle of a half-hour, its energy is shared in proportion.
          </li>
          <li>
            It only counts regulated tariffs, and recommends neither an option nor a supplier. The
            free public comparison of the offers is the one of the{" "}
            <a href="https://comparateur.energie-info.fr">national energy ombudsman</a> (in French).
          </li>
          <li>
            Running an appliance at night while you sleep has its risks: follow the advice of its
            manufacturer.
          </li>
        </ul>
        <p className="note">
          Colours of the Tempo days: <a href={tempo.source_url}>{tempo.source}</a>, {tempo.licence},
          known from {day(tempo.first)} to {day(tempo.last)}.
        </p>
      </section>
      <p className="sr-only" aria-live="polite">
        {costs.after.dual !== null && costs.before.dual !== null
          ? `With off-peak hours, ${euro(costs.after.dual)}, ${change(costs.after.dual - costs.before.dual)}. ${count(before.total / 1000)} kWh.`
          : ""}
      </p>
    </>
  );
}
