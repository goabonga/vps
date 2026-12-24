// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { costsOf } from "./analyse";
import {
  ApiError,
  type KeptSummary,
  type Reference,
  deleteSummary,
  energiesIn,
  readSummary,
} from "./client";
import { CostBars, CostTable } from "./Costs";
import { sumOf } from "./tariff";
import { HABIT_NAMES, clock, count, day, kwh, month, plural } from "./words";

/** A summary that was kept: its prices, then the ones of today when they changed. */
export function Kept({
  apiUrl,
  secret,
  reference,
  onClose,
}: {
  apiUrl: string;
  secret: string;
  reference: Reference;
  onClose: () => void;
}) {
  const [kept, setKept] = useState<KeptSummary | "loading" | "gone" | "away" | "deleted">(
    "loading",
  );
  const [asked, setAsked] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    readSummary(apiUrl, secret).then(
      (found) => current && setKept(found),
      (error) =>
        current && setKept(error instanceof ApiError && error.status === 404 ? "gone" : "away"),
    );
    return () => {
      current = false;
    };
  }, [apiUrl, secret]);

  const close = (
    <button type="button" className="button" onClick={onClose}>
      Go to the first page
    </button>
  );
  if (kept === "loading") return <p role="status">Opening the summary…</p>;
  if (typeof kept === "string") {
    const text = {
      gone: "This link opens no summary. It may have been deleted, or erased after a year.",
      away: "The server does not answer. Your summary is not lost: load the page again later.",
      deleted: "The summary is deleted. Nothing of it is left in the database.",
    }[kept];
    return (
      <section>
        <p role="status">{text}</p>
        {close}
      </section>
    );
  }

  const { content, created_on, expires_on } = kept;
  const [before, after] = [content.before, content.after].map((months) =>
    sumOf(months.map(energiesIn)),
  );
  const { grid } = reference;
  const newer = grid.applies_from > content.grid && !content.edited;
  const current = grid.powers.find((power) => power.kva === content.kva);
  const [first, last] = [content.before[0]!.month, content.before.at(-1)!.month];
  const remove = async () => {
    setFailed(false);
    try {
      await deleteSummary(apiUrl, secret);
      setKept("deleted");
    } catch {
      setFailed(true);
    }
  };
  const ranges = (all: { from: number; to: number }[]) =>
    all.map(({ from, to }) => `${clock(from)} to ${clock(to)}`).join(", ") || "none";
  const { winter, summer } = content.off_peak;
  return (
    <>
      <section>
        <h1>
          {kwh(before!.total)}, from {month(first)} to {month(last)}
        </h1>
        <p className="note">
          Summary kept on {day(created_on)}, erased on {day(expires_on)}. {content.kva} kVA,
          off-peak hours: {ranges(winter)}
          {JSON.stringify(winter) !== JSON.stringify(summer) && ` (in summer: ${ranges(summer)})`}.
        </p>
        {content.habits.length > 0 && (
          <ul>
            {content.habits.map((habit, index) => (
              <li key={index}>
                {HABIT_NAMES[habit.kind]}: from {clock(habit.from)} to {clock(habit.to)}, found on{" "}
                {plural(habit.found, "day")} out of {habit.looked}.
              </li>
            ))}
          </ul>
        )}
      </section>
      {newer && current && (
        <section>
          <h2>At the prices of {day(grid.applies_from)}</h2>
          <CostBars
            before={costsOf(current, before!)}
            after={costsOf(current, after!)}
            moved={content.habits.length > 0}
          />
        </section>
      )}
      <section>
        <h2>
          {content.edited
            ? "At the prices that you typed"
            : `At the prices of ${day(content.grid)}`}
        </h2>
        <CostBars
          before={costsOf(content.prices, before!)}
          after={costsOf(content.prices, after!)}
          moved={content.habits.length > 0}
        />
        <details>
          <summary>Count it again by hand</summary>
          <CostTable
            label="The details of the count"
            prices={content.prices}
            energies={before!}
            costs={costsOf(content.prices, before!)}
          />
        </details>
        <details>
          <summary>The energy of each month, as the server keeps it</summary>
          <div className="scroll" tabIndex={0} role="region" aria-label="The energy of each month">
            <table>
              <thead>
                <tr>
                  {["Month", "Peak", "Off-peak", "Blue", "White", "Red"].map((name) => (
                    <th key={name} scope="col">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {content.before.map((one) => (
                  <tr key={one.month}>
                    <th scope="row">{month(one.month)}</th>
                    {[
                      one.peak,
                      one.off,
                      one.tempo[0] + one.tempo[1],
                      one.tempo[2] + one.tempo[3],
                      one.tempo[4] + one.tempo[5],
                    ].map((wh, index) => (
                      <td key={index}>{count(wh / 1000)} kWh</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>
      <section className="keep">
        <h2>Delete this summary</h2>
        {asked ? (
          <p role="group" aria-label="Confirm the deletion">
            It cannot be found again.{" "}
            <button type="button" className="button danger" onClick={remove} autoFocus>
              Delete for good
            </button>{" "}
            <button type="button" className="quiet" onClick={() => setAsked(false)}>
              Keep it
            </button>
          </p>
        ) : (
          <p>
            {close}{" "}
            <button type="button" className="quiet" onClick={() => setAsked(true)}>
              Delete this summary
            </button>
          </p>
        )}
        {failed && (
          <p className="note warn" role="alert">
            The deletion failed. Try again.
          </p>
        )}
      </section>
    </>
  );
}
