// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { Client, type OwnShift, type OwnState } from "./client";
import { reach } from "./plan";
import { date, dayName, dayOf, hours, minutes } from "./time";
import { ErrorNote, SureButton } from "./ui";
import { useAction } from "./useAction";

/** The page of a volunteer: their own shifts, and nobody else. */
export function MyPage({ apiUrl, secret }: { apiUrl: string; secret: string }) {
  const client = useMemo(() => new Client(apiUrl, secret), [apiUrl, secret]);
  const [state, setState] = useState<OwnState | null>(null);
  const { busy, error, run } = useAction();
  useEffect(() => {
    void run(async () => setState(await client.mine()));
  }, [client, run]);

  if (!state) {
    return <main>{error ? <ErrorNote error={error} /> : <p role="status">Opening…</p>}</main>;
  }
  const { phone, mail } = reach(state.contact);
  const days = [...new Set(state.shifts.map((one) => dayOf(minutes(one.starts_at))))];
  const isNew = (shift: OwnShift) => state.news?.added.includes(shift.id);
  return (
    <main className="mine">
      <p className="of">{state.event}</p>
      <h1>{state.name}, your shifts</h1>
      <ErrorNote error={error} />
      {state.news && (
        <section className="news" aria-label="Change">
          <h2>Your shifts have changed</h2>
          {state.news.removed.length > 0 && (
            <p>
              You are no longer expected at:{" "}
              {state.news.removed
                .map(
                  (one) => `${one.post}, ${dayName(dayOf(minutes(one.starts_at)))}, ${hours(one)}`,
                )
                .join("; ")}
              .
            </p>
          )}
          {state.news.added.length > 0 && <p>The new shifts are marked below.</p>}
          <button
            type="button"
            className="main"
            disabled={busy}
            onClick={() => run(async () => setState(await client.seen()))}
          >
            I have seen it
          </button>
        </section>
      )}
      {state.shifts.length === 0 && <p>No shift for now.</p>}
      {days.map((day) => (
        <section key={day}>
          <h2>{dayName(day)}</h2>
          <ul>
            {state.shifts
              .filter((one) => dayOf(minutes(one.starts_at)) === day)
              .map((shift) => (
                <li key={shift.id} className={shift.absent ? "absent" : ""}>
                  <p className="hours">{hours(shift)}</p>
                  <h3>
                    {shift.post} {isNew(shift) && <em>new</em>}
                  </h3>
                  {shift.place && <p>{shift.place}</p>}
                  {shift.absent ? (
                    <p>
                      <strong>Your absence is noted.</strong> If you can come after all, call the
                      coordinator.
                    </p>
                  ) : (
                    <SureButton
                      sure="Confirm my absence"
                      disabled={busy}
                      onSure={() => run(async () => setState(await client.cannotCome(shift.id)))}
                    >
                      I cannot come
                    </SureButton>
                  )}
                </li>
              ))}
          </ul>
        </section>
      ))}
      {state.contact && (
        <p className="call">
          A question?{" "}
          {phone ? (
            <a href={`tel:${phone}`}>{state.contact}</a>
          ) : mail ? (
            <a href={`mailto:${mail}`}>{mail}</a>
          ) : (
            state.contact
          )}
        </p>
      )}
      <p className="aside">
        This link is personal: it only shows your own shifts. Your data is deleted on{" "}
        {date(state.expires_at)}.
      </p>
    </main>
  );
}
