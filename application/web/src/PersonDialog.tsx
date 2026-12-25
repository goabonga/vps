// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Volunteer } from "./client";
import { isAbsent, type Plan, shiftName, sorted } from "./plan";
import { ownLink } from "./route";
import { list } from "./texts";
import { dayName, dayOf, dayStart, hour, minutes, moment } from "./time";
import { CopyButton, Dialog, ErrorNote, SureButton } from "./ui";

export function PersonDialog({
  plan,
  person,
  busy,
  error,
  onClose,
  onAbsent,
  onBack,
  onChange,
  onDelete,
}: {
  plan: Plan;
  person: Volunteer;
  busy: boolean;
  error: unknown;
  onClose: () => void;
  onAbsent: (start: string, end: string) => void;
  onBack: (away: string) => void;
  onChange: (change: { standby?: boolean; alone?: boolean }) => void;
  onDelete: () => void;
}) {
  const shifts = sorted(plan, person.shifts);
  const friends = plan.state.volunteers.filter(
    (one) => one.circle && one.circle === person.circle && one.id !== person.id,
  );
  const first = plan.days[0] ?? 0;
  const last = plan.days.at(-1) ?? first;
  const facts = [
    ["Contact", person.contact],
    ["Skills", person.skills.join(", ")],
    ["Wishes", person.wishes.join(", ")],
    ["Refuses", person.refuses.join(", ")],
  ].filter(([, value]) => value);

  return (
    <Dialog title={person.name} onClose={onClose}>
      <ErrorNote error={error} />
      <section>
        <h3>Their shifts</h3>
        {shifts.length === 0 && <p>None for now.</p>}
        <ul className="own">
          {shifts.map((id) => {
            const shift = plan.shifts.get(id);
            return shift ? (
              <li key={id}>
                <span>
                  {dayName(dayOf(minutes(shift.starts_at)))}
                  <br />
                  <strong>{shiftName(plan, id)}</strong>
                </span>
                {isAbsent(person, shift) ? (
                  <em>not coming</em>
                ) : (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onAbsent(shift.starts_at, shift.ends_at)}
                  >
                    Not coming
                    <span className="hidden">: {shiftName(plan, id)}</span>
                  </button>
                )}
              </li>
            ) : null;
          })}
        </ul>
        <button
          type="button"
          disabled={busy}
          onClick={() => onAbsent(moment(dayStart(first)), moment(dayStart(last + 1)))}
        >
          Not coming at all
        </button>
      </section>

      {person.away.length > 0 && (
        <section>
          <h3>Absences</h3>
          <ul className="own">
            {person.away.map((away) => (
              <li key={away.id}>
                <span>
                  {dayName(dayOf(minutes(away.starts_at)))}, {hour(minutes(away.starts_at))} →{" "}
                  {dayName(dayOf(minutes(away.ends_at) - 1))}, {hour(minutes(away.ends_at))}
                  {!away.unexpected && <small> planned</small>}
                </span>
                {away.unexpected && (
                  <button type="button" disabled={busy} onClick={() => onBack(away.id)}>
                    Coming after all
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <dl>
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
          {friends.length > 0 && (
            <div>
              <dt>Works with</dt>
              <dd>
                {list(friends.map((one) => one.name))}{" "}
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => onChange({ alone: true })}
                >
                  Agrees to be apart
                </button>
              </dd>
            </div>
          )}
        </dl>
        <label className="check">
          <input
            type="checkbox"
            checked={person.standby}
            disabled={busy}
            onChange={(event) => onChange({ standby: event.target.checked })}
          />
          Offers to stand in
        </label>
      </section>

      <footer>
        <CopyButton text={ownLink(person.secret)}>Copy their personal link</CopyButton>
        <SureButton sure="Yes, delete them" disabled={busy} onSure={onDelete}>
          Delete their data
        </SureButton>
      </footer>
    </Dialog>
  );
}
