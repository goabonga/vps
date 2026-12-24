// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Effect } from "./analyse";
import type { Curve } from "./curve";
import { type Habit, KINDS, type Kind, newHabit, usualStart } from "./habit";
import { OPTIONS } from "./tariff";
import {
  HABIT_NAMES,
  OPTION_NAMES,
  change,
  clock,
  duration,
  fromField,
  numberIn,
  plural,
} from "./words";

export const MAX_HABITS = 6;

function NumberField({
  label,
  unit,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  unit: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
}) {
  // What is typed stays as it is until it makes a number of the range.
  const [typed, setTyped] = useState<string>();
  const parsed = numberIn(typed ?? "");
  const wrong = typed !== undefined && !(parsed >= min && parsed <= max);
  return (
    <label>
      {label}
      <span className="with-unit">
        <input
          inputMode="decimal"
          autoComplete="off"
          value={typed ?? value}
          aria-invalid={wrong}
          onChange={(event) => {
            const text = event.target.value;
            setTyped(text);
            const next = numberIn(text);
            if (next >= min && next <= max) onChange(next);
          }}
          onBlur={() => setTyped(undefined)}
        />
        {unit}
      </span>
    </label>
  );
}

function TimeField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <label>
      {label}
      <input
        type="time"
        required
        value={clock(value)}
        onChange={(event) => {
          const next = fromField(event.target.value);
          if (next !== undefined) onChange(next);
        }}
      />
    </label>
  );
}

function HabitCard({
  effect: { habit, move, saved },
  curve,
  onChange,
  onRemove,
}: {
  effect: Effect;
  curve: Curve;
  onChange: (habit: Habit) => void;
  onRemove: () => void;
}) {
  const [searched, setSearched] = useState<string>();
  const set = (part: Partial<Habit>) => onChange({ ...habit, ...part });
  const search = () => {
    const found = usualStart(curve, habit);
    setSearched(
      found
        ? `Most often around ${clock(found.from)} (${plural(found.days, "day")}).`
        : "No hour shows such an appliance.",
    );
    if (found) set({ from: found.from });
  };
  const seldom = move.looked > 0 && move.found < move.looked / 10;
  return (
    <li className="habit" data-testid={`habit-${habit.kind}`}>
      <div className="habit-head">
        <h3>{HABIT_NAMES[habit.kind]}</h3>
        <button type="button" className="quiet" onClick={onRemove}>
          Remove<span className="sr-only">: {HABIT_NAMES[habit.kind]}</span>
        </button>
      </div>
      <p className="habit-move">
        <span>{clock(habit.from)}</span>
        <span aria-label="moved to">→</span>
        <strong>{clock(habit.to)}</strong>
      </p>
      <dl className="habit-saved">
        {OPTIONS.filter((option) => saved[option] !== null).map((option) => (
          <div key={option}>
            <dt lang="fr">{OPTION_NAMES[option]}</dt>
            <dd>{change(saved[option]!)}</dd>
          </div>
        ))}
      </dl>
      <p className={seldom ? "note warn" : "note"}>
        {move.looked === 0
          ? "No day was measured at this hour: nothing is moved."
          : `Found and moved on ${plural(move.found, "day")} out of ${move.looked} measured.${
              seldom ? "  That is few: the hour or the energy may be wrong." : ""
            }${move.estimatedWh > 0 ? "  Extended on average to the estimated days." : ""}`}
      </p>
      <div className="fields">
        <TimeField label="Starts around" value={habit.from} onChange={(from) => set({ from })} />
        <TimeField label="Would start at" value={habit.to} onChange={(to) => set({ to })} />
        <NumberField
          label="Energy each time"
          unit="kWh"
          value={habit.kwh}
          min={0.1}
          max={100}

          onChange={(kwh) => set({ kwh })}
        />
        <label>
          Duration
          <select
            value={habit.minutes}
            onChange={(event) => set({ minutes: Number(event.target.value) })}
          >
            {Array.from({ length: 16 }, (_, index) => (index + 1) * 30).map((minutes) => (
              <option key={minutes} value={minutes}>
                {duration(minutes)}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label="At most"
          unit="times a week"
          value={habit.perWeek}
          min={1}
          max={7}
          onChange={(perWeek) => set({ perWeek: Math.round(perWeek) })}
        />
      </div>
      <p className="habit-search">
        <button type="button" className="quiet" onClick={search}>
          Find the hour in my curve
        </button>
        <span aria-live="polite">{searched}</span>
      </p>
    </li>
  );
}

export function Habits({
  effects,
  curve,
  target,
  onChange,
}: {
  effects: Effect[];
  curve: Curve;
  /** Where a new habit goes: the start of the off-peak hours. */
  target: number;
  onChange: (habits: Habit[]) => void;
}) {
  const habits = effects.map(({ habit }) => habit);
  const add = (kind: Kind) => {
    const id = Math.max(0, ...habits.map((habit) => habit.id)) + 1;
    onChange([...habits, newHabit(kind, id, curve, target)]);
  };
  return (
    <>
      <ul className="habits">
        {effects.map((effect) => (
          <HabitCard
            key={effect.habit.id}
            effect={effect}
            curve={curve}
            onChange={(next) => onChange(habits.map((one) => (one.id === next.id ? next : one)))}
            onRemove={() => onChange(habits.filter((one) => one.id !== effect.habit.id))}
          />
        ))}
      </ul>
      {habits.length < MAX_HABITS && (
        <p className="add">
          Add:
          {KINDS.map((kind) => (
            <button key={kind} type="button" onClick={() => add(kind)}>
              {HABIT_NAMES[kind]}
            </button>
          ))}
        </p>
      )}
    </>
  );
}
