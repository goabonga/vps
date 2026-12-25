// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { CSSProperties } from "react";

import type { Change, Shift } from "./client";
import { free, type Plan, type Seat, seatsOf, type Status } from "./plan";
import { count } from "./texts";
import { dayOf, hour, hours, minutes } from "./time";

/** A column of the grid. */
const STEP = 15;
const SPOKEN: Record<Status, string> = {
  there: "",
  absent: " (is not coming)",
  coming: " (proposed here)",
  leaving: " (would go elsewhere)",
};

/** A day: a line for each post, on the scale of the hours. On a phone, a list. */
export function Board({
  plan,
  day,
  preview,
  onPerson,
}: {
  plan: Plan;
  day: number;
  preview: Change[];
  onPerson: (id: string) => void;
}) {
  const shifts = plan.state.shifts.filter((one) => dayOf(minutes(one.starts_at)) === day);
  const seats = seatsOf(plan, preview);
  const first = Math.min(...shifts.map((one) => minutes(one.starts_at)));
  const start = Math.floor(first / 60) * 60;
  const last = Math.max(...shifts.map((one) => minutes(one.ends_at)));
  const steps = Math.ceil((Math.ceil(last / 60) * 60 - start) / STEP);
  const grid = { "--steps": steps } as CSSProperties;
  const every = steps * STEP > 14 * 60 ? 120 : 60;
  const marks = Array.from(
    { length: Math.ceil((steps * STEP) / every) },
    (_, i) => start + i * every,
  );

  return (
    <div className="posts" style={grid}>
      <div className="clock" aria-hidden="true">
        {marks.map((mark) => (
          <span key={mark} style={{ gridColumnStart: (mark - start) / STEP + 1 }}>
            {hour(mark)}
          </span>
        ))}
      </div>
      {plan.state.posts.map((post) => {
        const own = shifts.filter((one) => one.post_id === post.id);
        return own.length === 0 ? null : (
          <section key={post.id} className="post" aria-label={post.name}>
            <h3>
              {post.name}
              <small>{[post.place, post.skill].filter(Boolean).join(" · ")}</small>
            </h3>
            <ul>
              {own.map((shift) => (
                <ShiftBlock
                  key={shift.id}
                  shift={shift}
                  seats={seats.get(shift.id) ?? []}
                  start={start}
                  deserted={plan.state.deserted.includes(shift.id)}
                  onPerson={onPerson}
                />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function ShiftBlock({
  shift,
  seats,
  start,
  deserted,
  onPerson,
}: {
  shift: Shift;
  seats: Seat[];
  start: number;
  deserted: boolean;
  onPerson: (id: string) => void;
}) {
  const from = Math.floor((minutes(shift.starts_at) - start) / STEP) + 1;
  const to = Math.ceil((minutes(shift.ends_at) - start) / STEP) + 1;
  const missing = free(shift, seats);
  const under = shift.needed - missing < shift.minimum;
  return (
    <li
      className={`shift ${missing ? (deserted ? "deserted" : "short") : "full"}`}
      style={{ "--from": from, "--to": to } as CSSProperties}
    >
      <p className="hours">
        {hours(shift)}
        <span>
          {shift.needed - missing}/{shift.needed}
        </span>
      </p>
      <ul>
        {seats.map(({ person, status }) => (
          <li key={person.id + status}>
            <button type="button" className={`name ${status}`} onClick={() => onPerson(person.id)}>
              {person.name}
              <span className="hidden">{SPOKEN[status]}</span>
            </button>
          </li>
        ))}
        {missing > 0 && (
          <li className="hole">
            {count(missing, "empty place")}
            {under && <strong>: post closed</strong>}
          </li>
        )}
      </ul>
    </li>
  );
}
