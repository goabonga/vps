// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { BasketDetail, BasketStrip } from "./Baskets";
import type { Change } from "./client";
import { consequences } from "./consequences";
import { addLine, newId, putChange, removeChange } from "./edit";
import { KINDS, tasksOf } from "./tasks";
import { Tag, WeekInput } from "./ui";
import type { Workshop } from "./usePlan";
import { addWeeks, mondayOf, named, told } from "./weeks";
import { beds, count, metres, type Names, nameOf } from "./words";

function happened(change: Change, names: Names): string {
  switch (change.kind) {
    case "late":
      return `${count(change.weeks, "week", "weeks")} late`;
    case "lost":
      return `${change.percent}% lost since ${named(change.week)}`;
    case "place":
      return `placed on bed ${change.bed}`;
    case "resow":
      return `${names.line(change.line)} for ${named(change.planned)}, ${beds(change.quarters)}`;
  }
}

function Changes({ workshop, names }: { workshop: Workshop; names: Names }) {
  const { view, change } = workshop;
  const { result, plan } = view;
  if (plan.changes.length === 0) {
    return (
      <p className="calm">
        Nothing yet. To note a delay or a loss, touch a planting in the list below, or a bar of the
        plan.
      </p>
    );
  }
  return (
    <ul className="changes">
      {plan.changes.map((one) => {
        const orphan = result.orphans.includes(one.id);
        const key = one.kind === "resow" ? "" : `${one.line}-${one.rank}`;
        const effects = key ? consequences(result, key) : [];
        return (
          <li key={one.id}>
            <Tag crop={names.crop(one.line)} />
            <div>
              <strong>
                {one.kind === "resow"
                  ? "Sown again"
                  : orphan
                    ? names.line(one.line)
                    : names.planting(key)}
              </strong>
              : {happened(one, names)}.
              {orphan && (
                <p className="warning">
                  The plan has changed since: this note does not match a planting any more, and does
                  not count.
                </p>
              )}
              {effects.map((effect) => (
                <p key={effect.line} className="effect">
                  → {names.line(effect.line)}: missing from the baskets of {told(effect.weeks)}
                </p>
              ))}
              {!orphan && (one.kind === "late" || one.kind === "lost") && effects.length === 0 && (
                <p className="calm">→ No basket suffers from it.</p>
              )}
            </div>
            <button
              type="button"
              className="quiet"
              aria-label={`Delete the note: ${names.line(one.line)}, ${happened(one, names)}`}
              onClick={() => change((now) => removeChange(now, one.id))}
            >
              Delete
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function Advice({ workshop, names }: { workshop: Workshop; names: Names }) {
  const { view, change } = workshop;
  const { result } = view;
  const { again, others } = result.advice;
  if (again.length === 0) {
    return <p className="calm">No coming basket needs to be saved.</p>;
  }
  return (
    <>
      <ul className="advice">
        {again.map(({ line, missing, sowing }) => (
          <li key={line}>
            <Tag crop={names.crop(line)} />
            <div>
              <strong>{names.line(line)}</strong>: missing in {told(missing)}.{" "}
              {sowing ? (
                <>
                  A sowing {sowing.sow === result.now ? "this week" : `in ${named(sowing.sow)}`}{" "}
                  gives from {named(sowing.ready)} and saves {told(sowing.weeks)}. It needs{" "}
                  {beds(sowing.quarters)}
                  {sowing.empty < sowing.quarters
                    ? `, and only ${beds(sowing.empty)} left free.`
                    : ", and there is room."}
                </>
              ) : (
                <>Too late to sow again: nothing would come in time.</>
              )}
            </div>
            {sowing && (
              <button
                type="button"
                onClick={() =>
                  change((now) =>
                    putChange(now, {
                      kind: "resow",
                      id: newId(),
                      line,
                      planned: sowing.plant,
                      quarters: sowing.quarters,
                    }),
                  )
                }
              >
                Sow again
              </button>
            )}
          </li>
        ))}
      </ul>
      {others.length > 0 && (
        <>
          <h3>Other vegetables, sown now, could fill these baskets</h3>
          <ul className="advice">
            {others.map((one) => (
              <li key={one.crop}>
                <Tag crop={one.crop} />
                <div>
                  <strong>{nameOf(one.crop)}</strong>: harvest from {named(one.ready)}, for{" "}
                  {told(one.weeks)}. It needs {beds(one.quarters)}, with {beds(one.empty)} free.
                </div>
                <button
                  type="button"
                  onClick={() =>
                    change((now) =>
                      addLine(now, {
                        id: newId(),
                        crop: one.crop,
                        portion: one.portion,
                        first: one.ready,
                        last: one.weeks.at(-1) ?? one.ready,
                        every: 1,
                        tunnel: false,
                        custom: {},
                      }),
                    )
                  }
                >
                  Promise
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="note">
        These dates come from the same assumptions as the plan, and do not count the frost that ends
        the summer harvests. You know better what still grows on your farm.
      </p>
    </>
  );
}

function NextWeeks({
  workshop,
  names,
  onOpen,
}: {
  workshop: Workshop;
  names: Names;
  onOpen: (key: string) => void;
}) {
  const { result, plan } = workshop.view;
  const [length, setLength] = useState(4);
  const end = addWeeks(result.now, length);
  const tasks = tasksOf(result, names).filter((one) => one.week >= result.now && one.week < end);
  const weeks = [...new Set(tasks.map((one) => one.week))];
  return (
    <>
      {weeks.length === 0 && <p className="calm">Nothing to sow nor to plant in these weeks.</p>}
      {weeks.map((week) => (
        <div key={week} className="week">
          <h3>{named(week)}</h3>
          <ul>
            {tasks
              .filter((one) => one.week === week)
              .map((one) => (
                <li key={`${one.kind} ${one.planting.key}`}>
                  <button type="button" onClick={() => onOpen(one.planting.key)}>
                    <Tag crop={names.crop(one.planting.line)} />
                    <span>
                      {KINDS[one.kind]}: <strong>{names.planting(one.planting.key)}</strong>
                      <small>
                        {" "}
                        {metres(one.quarters, plan.farm.bed_metres)} of bed
                        {one.beds.length > 0 && `, no. ${one.beds.join(", ")}`}
                      </small>
                    </span>
                  </button>
                </li>
              ))}
          </ul>
        </div>
      ))}
      <button type="button" className="quiet" onClick={() => setLength(length + 4)}>
        Show four more weeks
      </button>
    </>
  );
}

export function SeasonTab({
  workshop,
  names,
  onOpen,
}: {
  workshop: Workshop;
  names: Names;
  onOpen: (key: string) => void;
}) {
  const { view, plan, change } = workshop;
  const { result } = view;
  const [week, setWeek] = useState("");
  const selected =
    result.baskets.find((one) => one.week === week) ??
    result.baskets.find((one) => one.week >= result.now && one.expected.state !== "full") ??
    result.baskets.find((one) => one.week >= result.now) ??
    result.baskets[0];
  if (view.plan.lines.length === 0 || !selected) {
    return <p>Promise a vegetable first: the season is then followed here.</p>;
  }
  const today = mondayOf(new Date().toISOString().slice(0, 10));
  return (
    <>
      <div className="today">
        <label htmlFor="now">This is the week of</label>
        <WeekInput
          id="now"
          value={result.now}
          onValue={(now) => change((one) => ({ ...one, now }))}
        />
        {plan.now !== null && plan.now !== today && (
          <button
            type="button"
            className="quiet"
            onClick={() => change((one) => ({ ...one, now: null }))}
          >
            Back to today
          </button>
        )}
      </div>
      <BasketStrip
        result={result}
        variety={view.plan.farm.variety}
        names={names}
        selected={selected.week}
        onSelect={setWeek}
      />
      <BasketDetail basket={selected} names={names} />
      <div className="columns">
        <section>
          <h2>What happened</h2>
          <Changes workshop={workshop} names={names} />
          <h2>What can still be done</h2>
          <Advice workshop={workshop} names={names} />
        </section>
        <section>
          <h2>To do</h2>
          <p className="note">Touch a planting to note a delay or a loss.</p>
          <NextWeeks workshop={workshop} names={names} onOpen={onOpen} />
        </section>
      </div>
    </>
  );
}
