// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Farm } from "./client";
import { Field, NumberInput, WeekInput } from "./ui";

const LAST = { "04-10": "10 April", "04-20": "20 April", "04-30": "30 April", "05-10": "10 May" };
const FIRST = {
  "10-10": "10 October",
  "10-20": "20 October",
  "10-30": "30 October",
  "11-10": "10 November",
};

/** The farm: what the promise is made with. */
export function FarmForm({
  farm,
  onChange,
}: {
  farm: Farm;
  onChange: (values: Partial<Farm>) => void;
}) {
  const number = (name: keyof Farm, min: number, max: number) => ({
    value: farm[name] as number,
    min,
    max,
    onValue: (value: number) => onChange({ [name]: value }),
  });
  return (
    <div className="fields">
      <Field label="Baskets a week">
        {(ids) => <NumberInput {...ids} {...number("baskets", 1, 500)} />}
      </Field>
      <Field label="First basket">
        {(ids) => (
          <WeekInput
            {...ids}
            value={farm.first}
            max={farm.last}
            onValue={(first) => first <= farm.last && onChange({ first })}
          />
        )}
      </Field>
      <Field label="Last basket">
        {(ids) => (
          <WeekInput
            {...ids}
            value={farm.last}
            min={farm.first}
            onValue={(last) => last >= farm.first && onChange({ last })}
          />
        )}
      </Field>
      <Field label="Minimum of vegetables" hint="Below it, the basket is thin.">
        {(ids) => <NumberInput {...ids} {...number("variety", 1, 15)} />}
      </Field>
      <Field label="Beds outside">
        {(ids) => <NumberInput {...ids} {...number("beds", 0, 100)} />}
      </Field>
      <Field label="Beds in a tunnel">
        {(ids) => <NumberInput {...ids} {...number("tunnel_beds", 0, 40)} />}
      </Field>
      <Field label="Length of a bed (m)">
        {(ids) => <NumberInput {...ids} {...number("bed_metres", 3, 200)} />}
      </Field>
      <Field label="Width (cm)">
        {(ids) => <NumberInput {...ids} {...number("bed_centimetres", 30, 300)} />}
      </Field>
      <Field label="Safety margin (%)" hint="Taken away from all the yields.">
        {(ids) => <NumberInput {...ids} {...number("margin", 0, 60)} />}
      </Field>
      <Field label="Last frosts around">
        {(ids) => (
          <select
            {...ids}
            value={farm.last_frost}
            onChange={(event) => onChange({ last_frost: event.target.value })}
          >
            {Object.entries(LAST).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="First frosts around">
        {(ids) => (
          <select
            {...ids}
            value={farm.first_frost}
            onChange={(event) => onChange({ first_frost: event.target.value })}
          >
            {Object.entries(FIRST).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Gain of the tunnel (weeks)" hint="In spring as in autumn.">
        {(ids) => <NumberInput {...ids} {...number("tunnel_weeks", 0, 10)} />}
      </Field>
    </div>
  );
}
