// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Settings as Values } from "./analyse";
import type { Grid } from "./client";
import { type OffPeak, type Prices, type Range, lengthOf } from "./tariff";
import { clock, day, duration, fromField, numberIn } from "./words";

const MAX_RANGES = 6;

function Ranges({
  legend,
  ranges,
  onChange,
}: {
  legend: string;
  ranges: Range[];
  onChange: (ranges: Range[]) => void;
}) {
  const total = lengthOf(ranges);
  const set = (index: number, part: Partial<Range>) =>
    onChange(ranges.map((one, at) => (at === index ? { ...one, ...part } : one)));
  return (
    <fieldset>
      <legend>{legend}</legend>
      {ranges.map((range, index) => (
        <p className="range" key={index}>
          {(["from", "to"] as const).map((side) => (
            <label key={side}>
              {side === "from" ? "from" : "to"}
              <input
                type="time"
                required
                value={clock(range[side])}
                onChange={(event) => {
                  const minute = fromField(event.target.value);
                  if (minute !== undefined) set(index, { [side]: minute });
                }}
              />
            </label>
          ))}
          {ranges.length > 1 && (
            <button
              type="button"
              className="quiet"
              onClick={() => onChange(ranges.filter((_, at) => at !== index))}
            >
              Remove<span className="sr-only"> the hours from {clock(range.from)}</span>
            </button>
          )}
        </p>
      ))}
      {ranges.length < MAX_RANGES && (
        <button
          type="button"
          className="quiet"
          onClick={() => onChange([...ranges, { from: 12 * 60, to: 14 * 60 }])}
        >
          Add hours
        </button>
      )}
      {total !== 480 && (
        <p className="note warn">
          These hours last {duration(total)} a day. An off-peak contract has 8.
        </p>
      )}
    </fieldset>
  );
}

const same = ({ winter, summer }: OffPeak) => JSON.stringify(winter) === JSON.stringify(summer);

export function SettingsForm({
  grid,
  values: { kva, offPeak },
  split,
  onChange,
  onSplit,
}: {
  grid: Grid;
  values: Values;
  /** Whether the summer has its own hours. */
  split: boolean;
  onChange: (values: Values) => void;
  onSplit: (split: boolean) => void;
}) {
  const separate = split || !same(offPeak);
  return (
    <div className="settings">
      <label>
        Subscribed power
        <select
          value={kva}
          onChange={(event) => onChange({ kva: Number(event.target.value), offPeak })}
        >
          {grid.powers.map((power) => (
            <option key={power.kva} value={power.kva}>
              {power.kva} kVA
            </option>
          ))}
        </select>
      </label>
      <Ranges
        legend={separate ? "Off-peak hours, November to March" : "Off-peak hours"}
        ranges={offPeak.winter}
        onChange={(winter) =>
          onChange({ kva, offPeak: { winter, summer: separate ? offPeak.summer : winter } })
        }
      />
      {separate && (
        <Ranges
          legend="Off-peak hours, April to October"
          ranges={offPeak.summer}
          onChange={(summer) => onChange({ kva, offPeak: { ...offPeak, summer } })}
        />
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={separate}
          onChange={(event) => {
            onSplit(event.target.checked);
            if (!event.target.checked) {
              onChange({ kva, offPeak: { winter: offPeak.winter, summer: offPeak.winter } });
            }
          }}
        />
        My off-peak hours change in summer
      </label>
    </div>
  );
}

/** A price that anybody can correct, for instance with the ones of another contract. */
function PriceField({
  label,
  value,
  max,
  onChange,
}: {
  label: string;
  value: number;
  max: number;
  onChange: (value: number) => void;
}) {
  return (
    <label>
      {label}
      <input
        inputMode="decimal"
        autoComplete="off"
        key={value}
        defaultValue={value}
        required
        onBlur={(event) => {
          const next = numberIn(event.target.value);
          if (next >= 0 && next <= max) {
            if (next !== value) onChange(next);
          } else event.target.value = String(value);
        }}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
    </label>
  );
}

const PERIODS = ["Blue", "White", "Red"].flatMap((colour) => [
  `${colour}, peak`,
  `${colour}, off-peak`,
]);

export function PricesForm({
  grid,
  prices,
  edited,
  onChange,
  onReset,
  today,
}: {
  grid: Grid;
  prices: Prices;
  edited: boolean;
  onChange: (prices: Prices) => void;
  onReset: () => void;
  today: string;
}) {
  const { base, dual, tempo } = prices;
  const yearly = { max: 5000 };
  const energy = { max: 5 };
  return (
    <>
      <div className="prices">
        {base && (
          <fieldset>
            <legend>Base</legend>
            <PriceField
              label="Subscription, € a year"
              value={base.subscription}
              {...yearly}
              onChange={(subscription) => onChange({ ...prices, base: { ...base, subscription } })}
            />
            <PriceField
              label="kWh, €"
              value={base.kwh}
              {...energy}
              onChange={(kwh) => onChange({ ...prices, base: { ...base, kwh } })}
            />
          </fieldset>
        )}
        <fieldset>
          <legend lang="fr">Heures creuses</legend>
          <PriceField
            label="Subscription, € a year"
            value={dual.subscription}
            {...yearly}
            onChange={(subscription) => onChange({ ...prices, dual: { ...dual, subscription } })}
          />
          <PriceField
            label="Peak kWh, €"
            value={dual.peak}
            {...energy}
            onChange={(peak) => onChange({ ...prices, dual: { ...dual, peak } })}
          />
          <PriceField
            label="Off-peak kWh, €"
            value={dual.off}
            {...energy}
            onChange={(off) => onChange({ ...prices, dual: { ...dual, off } })}
          />
        </fieldset>
        {tempo && (
          <fieldset>
            <legend>Tempo</legend>
            <PriceField
              label="Subscription, € a year"
              value={tempo.subscription}
              {...yearly}
              onChange={(subscription) =>
                onChange({ ...prices, tempo: { ...tempo, subscription } })
              }
            />
            {PERIODS.map((label, index) => (
              <PriceField
                key={label}
                label={`${label}, €`}
                value={tempo.kwh[index]!}
                {...energy}
                onChange={(value) => {
                  const kwh = [...tempo.kwh] as typeof tempo.kwh;
                  kwh[index] = value;
                  onChange({ ...prices, tempo: { ...tempo, kwh } });
                }}
              />
            ))}
          </fieldset>
        )}
      </div>
      <p className="note">
        {edited ? "You changed these prices.  " : ""}
        Regulated prices, all taxes included, in force since {day(grid.applies_from)} and read again
        on {day(grid.read_on)}. Source: <a href={grid.source_url}>{grid.source}</a>, after{" "}
        <a href={grid.decision_url}>{grid.decision}</a>.
        {edited && (
          <button type="button" className="quiet" onClick={onReset}>
            Back to the published prices
          </button>
        )}
      </p>
      {today >= grid.next_change && (
        <p className="note warn" role="status">
          The prices have probably changed on {day(grid.next_change)}: check them.
        </p>
      )}
    </>
  );
}
