// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Client, Custom, Line, Method } from "./client";
import { correct } from "./edit";
import { NumberInput, Tag } from "./ui";
import { useCrops } from "./useCrops";
import type { Workshop } from "./usePlan";
import { dayFrom, dayAndMonth } from "./weeks";
import { nameOf, SOURCES } from "./words";

const NUMBERS = [
  { name: "yield_grams", title: "Yield (g per m² of bed)", min: 50, max: 50_000 },
  { name: "days", title: "Days in the bed before the harvest", min: 7, max: 350 },
  { name: "nursery", title: "Weeks in the nursery", min: 0, max: 20 },
  { name: "hold", title: "Weeks of harvest", min: 1, max: 40 },
  { name: "store", title: "Weeks in store", min: 0, max: 40 },
] as const;
const DAYS = [
  { name: "start", title: "Plant from (day/month)" },
  { name: "end", title: "Plant until (day/month)" },
] as const;

function Origin({
  method,
  name,
  onReset,
}: {
  method: Method;
  name: keyof Custom;
  onReset: () => void;
}) {
  const source = method.sources[name] ?? "guess";
  return source === "grower" ? (
    <button
      type="button"
      className="origin grower"
      onClick={onReset}
      title="Take the assumption back"
    >
      {SOURCES.grower} ✕
    </button>
  ) : (
    <small className={`origin ${source}`}>{SOURCES[source]}</small>
  );
}

function Row({
  line,
  method,
  range,
  onCorrect,
}: {
  line: Line;
  method: Method;
  range?: [number, number];
  onCorrect: (values: Custom) => void;
}) {
  return (
    <tr>
      <th scope="row">
        <Tag crop={line.crop} /> {nameOf(line.crop)}
      </th>
      {NUMBERS.map(({ name, title, min, max }) => (
        <td key={name} data-title={title}>
          {name === "store" && method.continuous ? (
            <small>eaten fresh</small>
          ) : (
            <>
              <NumberInput
                // Shows the assumption again once a correction is taken away.
                key={String(line.custom[name] ?? "none")}
                aria-label={`${title}: ${nameOf(line.crop)}`}
                value={line.custom[name] ?? method[name]}
                min={min}
                max={max}
                onValue={(value) => onCorrect({ [name]: value })}
              />
              <Origin method={method} name={name} onReset={() => onCorrect({ [name]: null })} />
              {name === "days" && range && range[0] !== range[1] && (
                <small className="range">
                  from {range[0]} to {range[1]}
                </small>
              )}
            </>
          )}
        </td>
      ))}
      {DAYS.map(({ name, title }) => (
        <td key={name} data-title={title}>
          <input
            type="text"
            inputMode="numeric"
            size={5}
            maxLength={8}
            key={method[name]}
            defaultValue={dayAndMonth(line.custom[name] ?? method[name])}
            aria-label={`${title}: ${nameOf(line.crop)}`}
            onBlur={(event) => {
              const value = dayFrom(event.target.value);
              if (value && value !== method[name]) {
                onCorrect({ [name]: value });
              } else {
                event.target.value = dayAndMonth(method[name]);
              }
            }}
          />
          <Origin method={method} name={name} onReset={() => onCorrect({ [name]: null })} />
        </td>
      ))}
    </tr>
  );
}

export function AssumptionsTab({ workshop, client }: { workshop: Workshop; client: Client }) {
  const { view, plan, change } = workshop;
  const crops = useCrops(client, plan.farm);
  const methods = new Map(view.result.lines.map((one) => [one.id, one.method]));
  return (
    <section>
      <h2>The assumptions, to correct</h2>
      <p className="notice">
        <strong>None of these numbers is a promise.</strong> The yields come from national averages
        of open fields, the durations from an American handbook written for the Tropics, the dates
        from an American gardening guide. Your soil, your varieties and your year will do otherwise.
        Replace them with your notebooks, starting with what has “no source”.
      </p>
      <div className="table-scroll">
        <table className="assumptions">
          <thead>
            <tr>
              <th scope="col">Vegetable</th>
              {[...NUMBERS, ...DAYS].map((one) => (
                <th key={one.name} scope="col">
                  {one.title}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {plan.lines.map((line) => {
              const method = methods.get(line.id);
              return (
                method && (
                  <Row
                    key={line.id}
                    line={line}
                    method={method}
                    range={crops.find((one) => one.id === line.crop)?.days_range}
                    onCorrect={(values) => change((now) => correct(now, line.id, values))}
                  />
                )
              );
            })}
          </tbody>
        </table>
      </div>
      <p>
        The safety margin of {plan.farm.margin}% is taken away from all the yields. It is set in
        “The farm”, on the first view. <a href="#/sources">Where these numbers come from</a>
      </p>
      <p className="note">
        What the calculation ignores: the slower growth of autumn, the frost that ends the summer
        harvests, the rotations between families, the varieties, the time of work and the weather.
      </p>
    </section>
  );
}
