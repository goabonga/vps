// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Client, Farm, Line, Plan } from "./client";
import { addLine, newId } from "./edit";
import { Field, NumberInput, WeekInput } from "./ui";
import { useCrops } from "./useCrops";
import { CROPS, nameOf } from "./words";

/** One vegetable of the promise. */
export function LineForm({
  line,
  farm,
  onChange,
  onRemove,
}: {
  line: Line;
  farm: Farm;
  onChange: (values: Partial<Line>) => void;
  onRemove: () => void;
}) {
  return (
    <div className="fields line-form">
      <Field label="Grams per basket">
        {(ids) => (
          <NumberInput
            {...ids}
            value={line.portion}
            min={10}
            max={5000}
            step={10}
            onValue={(portion) => onChange({ portion })}
          />
        )}
      </Field>
      <Field label="From the basket of">
        {(ids) => (
          <WeekInput
            {...ids}
            value={line.first}
            min={farm.first}
            max={line.last}
            onValue={(first) => first <= line.last && onChange({ first })}
          />
        )}
      </Field>
      <Field label="To the basket of">
        {(ids) => (
          <WeekInput
            {...ids}
            value={line.last}
            min={line.first}
            max={farm.last}
            onValue={(last) => last >= line.first && onChange({ last })}
          />
        )}
      </Field>
      <Field label="Rhythm">
        {(ids) => (
          <select
            {...ids}
            value={line.every}
            onChange={(event) => onChange({ every: Number(event.target.value) })}
          >
            <option value={1}>every week</option>
            <option value={2}>one week in two</option>
            <option value={3}>one week in three</option>
            <option value={4}>one week in four</option>
          </select>
        )}
      </Field>
      <div className="field check">
        <label>
          <input
            type="checkbox"
            checked={line.tunnel}
            onChange={(event) => onChange({ tunnel: event.target.checked })}
          />{" "}
          In a tunnel
        </label>
      </div>
      <div className="field">
        <button type="button" className="danger" onClick={onRemove}>
          Stop promising it
        </button>
      </div>
    </div>
  );
}

/** Adds a vegetable for the whole season: its weeks are then corrected in its form. */
export function AddLine({
  client,
  plan,
  change,
  onAdded,
}: {
  client: Client;
  plan: Plan;
  change: (edit: (plan: Plan) => Plan) => void;
  onAdded: (id: string) => void;
}) {
  const crops = useCrops(client, plan.farm);
  const [crop, setCrop] = useState("lettuce");
  const chosen = crops.find((one) => one.id === crop);
  const sorted = Object.keys(CROPS).sort((one, other) =>
    nameOf(one).localeCompare(nameOf(other), "en"),
  );
  const add = () => {
    const id = newId();
    const { first, last } = plan.farm;
    const portion = chosen?.portion ?? 300;
    const line = { id, crop, portion, first, last, every: 1, tunnel: false, custom: {} };
    change((now) => addLine(now, line));
    onAdded(id);
  };
  if (plan.lines.length >= 30) {
    return <p>At most thirty vegetables in a plan.</p>;
  }
  return (
    <div className="add">
      <Field label="Add a vegetable">
        {(ids) => (
          <select {...ids} value={crop} onChange={(event) => setCrop(event.target.value)}>
            {sorted.map((id) => (
              <option key={id} value={id}>
                {nameOf(id)}
              </option>
            ))}
          </select>
        )}
      </Field>
      <button type="button" onClick={add}>
        Promise
      </button>
    </div>
  );
}
