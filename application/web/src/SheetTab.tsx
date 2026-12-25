// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { BedMap } from "./BedsTab";
import { KINDS, type Task, tasksOf } from "./tasks";
import type { Workshop } from "./usePlan";
import { dayOf, longDay, mondayOf, numberOf } from "./weeks";
import { kilos, metres, type Names, nameOf, SOURCES, STATES } from "./words";

/** The sheets for the wall of the shed: the weeks, the beds, then the assumptions. */
export function SheetTab({ workshop, names }: { workshop: Workshop; names: Names }) {
  const { plan, result } = workshop.view;
  const tasks = tasksOf(result, names);
  const weeks = [...tasks, ...result.baskets].map((one) => one.week);
  const kinds = Object.keys(KINDS) as Task["kind"][];
  const crops = new Map(plan.lines.map((line) => [line.id, line.crop]));
  if (tasks.length === 0) {
    return <p>The sheet fills itself once a vegetable is promised.</p>;
  }
  const printed = longDay(new Date().toISOString().slice(0, 10));
  const title = plan.farm.name || "Crop plan";
  return (
    <div className="sheets">
      <div className="heading screen-only">
        <h2>The sheet for the wall</h2>
        <button type="button" onClick={() => print()}>
          Print
        </button>
      </div>
      <p className="screen-only note">
        In A4 or A3, landscape. The secret link of the plan is not on it. The dates count what
        happened until now.
      </p>
      <section className="sheet" tabIndex={0} aria-label="The weeks">
        <header>
          <h2>{title}: the weeks</h2>
          <p>
            {plan.farm.baskets} baskets. Printed on {printed}.
          </p>
        </header>
        <table className="calendar">
          <thead>
            <tr>
              <th scope="col">Week</th>
              {kinds.map((kind) => (
                <th key={kind} scope="col">
                  {KINDS[kind]}
                </th>
              ))}
              <th scope="col">Basket</th>
            </tr>
          </thead>
          <tbody>
            {[...new Set(weeks)].sort().map((week) => {
              const basket = result.baskets.find((one) => one.week === week);
              return (
                <tr key={week} className={week < mondayOf(result.now) ? "past" : ""}>
                  <th scope="row">
                    <b>{numberOf(week)}</b> {dayOf(week)}
                  </th>
                  {kinds.map((kind) => (
                    <td key={kind}>
                      {tasks
                        .filter((one) => one.week === week && one.kind === kind)
                        .map((one) => (
                          <span key={one.planting.key} className="todo">
                            {names.planting(one.planting.key)}{" "}
                            <small>
                              {metres(one.quarters, plan.farm.bed_metres)}
                              {one.beds.length > 0 && ` bed ${one.beds.join(", ")}`}
                            </small>
                          </span>
                        ))}
                    </td>
                  ))}
                  <td>
                    {basket &&
                      `${STATES[basket.expected.state].mark} ${basket.expected.count} vegetable${basket.expected.count > 1 ? "s" : ""}`}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="note">
          ● full basket, ◐ a promised vegetable is missing, ○ fewer than {plan.farm.variety}{" "}
          vegetables.
        </p>
      </section>
      <section className="sheet" tabIndex={0} aria-label="The beds">
        <header>
          <h2>{title}: the beds</h2>
          <p>
            One line for each bed of {plan.farm.bed_metres} m, cut in four quarters. T: in a tunnel.
          </p>
        </header>
        <BedMap pieces={result.actual} names={names} farm={plan.farm} now="" />
      </section>
      <section className="sheet" tabIndex={0} aria-label="What was assumed">
        <header>
          <h2>{title}: what was assumed</h2>
          <p>Assumptions to correct along the season, not promises.</p>
        </header>
        <table className="calendar">
          <thead>
            <tr>
              <th scope="col">Vegetable</th>
              <th scope="col">In a basket</th>
              <th scope="col">Yield per m²</th>
              <th scope="col">Days in the bed</th>
              <th scope="col">Harvested here (kg)</th>
            </tr>
          </thead>
          <tbody>
            {result.lines.map(({ id, method }) => (
              <tr key={id}>
                <th scope="row">{nameOf(crops.get(id) ?? "")}</th>
                <td>{kilos(plan.lines.find((one) => one.id === id)?.portion ?? 0)}</td>
                <td>
                  {kilos(method.yield_grams)}{" "}
                  <small>({SOURCES[method.sources.yield_grams ?? "guess"]})</small>
                </td>
                <td>
                  {method.days} <small>({SOURCES[method.sources.days ?? "guess"]})</small>
                </td>
                <td />
              </tr>
            ))}
          </tbody>
        </table>
        <p className="note">
          Yields: Eurostat, apro_cpsh1, France 2020-2024, less a safety margin of {plan.farm.margin}
          %. Durations: USDA, Agriculture Handbook 323. Dates: USDA, Home and Garden Bulletin 202.
        </p>
      </section>
    </div>
  );
}
