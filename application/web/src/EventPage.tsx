// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { Board } from "./Board";
import { ApiError, type Answer, type Change, Client, type EventState } from "./client";
import { People } from "./People";
import { PersonDialog } from "./PersonDialog";
import { planOf } from "./plan";
import { RepairPanel } from "./RepairPanel";
import { TellPanel } from "./TellPanel";
import { count, RULES } from "./texts";
import { date, dayName, dayOf, dayStart, duration, minutes, moment, now, shortDay } from "./time";
import { CopyButton, ErrorNote, SureButton } from "./ui";
import { useAction } from "./useAction";

const VIEWS = { plan: "Plan", people: "Volunteers", settings: "Settings" };

export function EventPage({ apiUrl, secret }: { apiUrl: string; secret: string }) {
  const client = useMemo(() => new Client(apiUrl, secret), [apiUrl, secret]);
  const [state, setState] = useState<EventState | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => client.event().then(setState, setError), [client]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!state) {
    return (
      <main>{error ? <ErrorNote error={error} /> : <p role="status">Opening the plan…</p>}</main>
    );
  }
  return <Event client={client} state={state} onState={setState} reload={load} />;
}

function Event({
  client,
  state,
  onState,
  reload,
}: {
  client: Client;
  state: EventState;
  onState: (state: EventState) => void;
  reload: () => Promise<void>;
}) {
  const plan = useMemo(() => planOf(state), [state]);
  const [view, setView] = useState<keyof typeof VIEWS>("plan");
  const [chosen, setChosen] = useState<number | null>(null);
  const [person, setPerson] = useState<string | null>(null);
  const [excluded, setExcluded] = useState<string[]>([]);
  // The fill that was asked: it takes the place of the repairs until it is applied or closed.
  const [filling, setFilling] = useState<Answer | null>(null);
  const [preview, setPreview] = useState<Change[]>([]);
  const { busy, error, run } = useAction();

  const today = dayOf(minutes(now()));
  const deserted = plan.shifts.get(state.deserted[0] ?? "");
  const day =
    chosen ??
    (deserted
      ? dayOf(minutes(deserted.starts_at))
      : plan.days.includes(today)
        ? today
        : (plan.days[0] ?? 0));
  const act = (action: () => Promise<EventState>) =>
    run(async () => {
      setFilling(null);
      setChosen(day);
      onState(await action());
    });
  const apply = (revision: number, changes: Change[]) =>
    run(async () => {
      // The page stays on the day that was just repaired.
      setChosen(day);
      try {
        onState(await client.apply(revision, changes));
        setExcluded([]);
      } catch (problem) {
        if (problem instanceof ApiError && problem.code === "changed") {
          await reload();
        }
        throw problem;
      } finally {
        setFilling(null);
      }
    });

  const working = (id: string) => state.volunteers.filter((one) => one.shifts.includes(id)).length;
  const empty = state.shifts.reduce(
    (sum, shift) => sum + Math.max(0, shift.needed - working(shift.id)),
    0,
  );
  const opened = person ? plan.people.get(person) : undefined;

  return (
    <main className="event">
      <header className="event-head">
        <h1>{state.name}</h1>
        <nav aria-label="Views">
          {(Object.keys(VIEWS) as (keyof typeof VIEWS)[]).map((name) => (
            <button
              key={name}
              type="button"
              aria-current={view === name ? "page" : undefined}
              onClick={() => setView(name)}
            >
              {VIEWS[name]}
            </button>
          ))}
        </nav>
      </header>

      {view === "plan" && (
        <>
          <AbsenceBar
            key={day}
            names={state.volunteers.map((one) => one.name)}
            day={day}
            busy={busy}
            onAbsent={(name, whole) => {
              const found = state.volunteers.find((one) => one.name === name);
              const last = plan.days.at(-1) ?? day;
              if (found) {
                void act(() =>
                  client.addAbsence(
                    found.id,
                    moment(dayStart(day)),
                    moment(dayStart((whole ? last : day) + 1)),
                  ),
                );
              }
            }}
          />
          <ErrorNote error={error} />
          <div className="workspace">
            <aside>
              <RepairPanel
                client={client}
                plan={plan}
                busy={busy}
                excluded={excluded}
                filling={filling}
                onExclude={(id) => setExcluded([...excluded, id])}
                onForget={() => setExcluded([])}
                onPreview={setPreview}
                onApply={apply}
                onCloseFill={() => setFilling(null)}
              />
              {empty > 0 && !filling && state.deserted.length === 0 && (
                <section className="panel">
                  <h2>{count(empty, "place never filled", "places never filled")}</h2>
                  <p>The same search can complete the plan, without breaking the rules.</p>
                  <button
                    type="button"
                    className="main"
                    disabled={busy}
                    onClick={() => run(async () => setFilling(await client.fills(now())))}
                  >
                    {busy ? "Searching…" : "Propose a complete plan"}
                  </button>
                </section>
              )}
              <TellPanel
                plan={plan}
                busy={busy}
                onTell={(id, told) => act(() => client.tell(id, told))}
              />
            </aside>
            <section className="board" aria-label="Plan of the day">
              <div className="days" role="group" aria-label="Day">
                {plan.days.map((one) => (
                  <button
                    key={one}
                    type="button"
                    aria-pressed={one === day}
                    onClick={() => setChosen(one)}
                  >
                    <span className="long">{dayName(one)}</span>
                    <span className="short" aria-hidden="true">
                      {shortDay(one)}
                    </span>
                  </button>
                ))}
              </div>
              <Board plan={plan} day={day} preview={preview} onPerson={setPerson} />
              <Broken plan={plan} />
            </section>
          </div>
        </>
      )}

      {view === "people" && (
        <>
          <ErrorNote error={error} />
          <People
            plan={plan}
            busy={busy}
            onPerson={setPerson}
            onAdd={(name, contact, skills) => act(() => client.addVolunteer(name, contact, skills))}
          />
        </>
      )}

      {view === "settings" && (
        <section className="settings">
          <h2>Rules of the plan</h2>
          <ul>
            <li>{duration(state.rules.pause)} of break between two shifts of a day;</li>
            <li>{duration(state.rules.rest)} of rest between two days;</li>
            <li>{duration(state.rules.day_limit)} of work a day at most.</li>
          </ul>
          <p>A day goes from 06:00 to 06:00: a late night counts with the evening before.</p>
          <h2>Your link</h2>
          <p>
            It is the only key to this plan. Whoever has it can see and change everything: do not
            send it to the volunteers, who each have their own.
          </p>
          <CopyButton text={location.href}>Copy the link of the coordinator</CopyButton>
          <h2>Delete</h2>
          <p>
            Everything is deleted on {date(state.expires_at)}. You can do it now: the links of the
            volunteers will stop working too.
          </p>
          <SureButton
            sure="Yes, delete everything"
            disabled={busy}
            onSure={() =>
              run(async () => {
                await client.deleteEvent();
                location.hash = "";
              })
            }
          >
            Delete the event
          </SureButton>
          <ErrorNote error={error} />
        </section>
      )}

      {opened && (
        <PersonDialog
          key={opened.id}
          plan={plan}
          person={opened}
          busy={busy}
          error={error}
          onClose={() => setPerson(null)}
          onAbsent={(start, end) => act(() => client.addAbsence(opened.id, start, end))}
          onBack={(away) => act(() => client.deleteAbsence(away))}
          onChange={(change) => act(() => client.changeVolunteer(opened.id, change))}
          onDelete={() => {
            setPerson(null);
            void act(() => client.deleteVolunteer(opened.id));
          }}
        />
      )}
    </main>
  );
}

/** The sentence that a coordinator hears on the phone. */
function AbsenceBar({
  names,
  day,
  busy,
  onAbsent,
}: {
  names: string[];
  day: number;
  busy: boolean;
  onAbsent: (name: string, whole: boolean) => void;
}) {
  const [name, setName] = useState("");
  const [whole, setWhole] = useState(false);
  const known = names.includes(name);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (known) {
      onAbsent(name, whole);
      setName("");
    }
  };
  return (
    <form className="absence" onSubmit={submit}>
      <input
        aria-label="Name of the absent person"
        placeholder="Name of the volunteer"
        list="names"
        autoComplete="off"
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <datalist id="names">
        {names.map((one) => (
          <option key={one} value={one} />
        ))}
      </datalist>
      <span>is not coming</span>
      <select
        aria-label="When"
        value={whole ? "whole" : "day"}
        onChange={(event) => setWhole(event.target.value === "whole")}
      >
        <option value="day">on {dayName(day)}</option>
        <option value="whole">from {dayName(day)} to the end</option>
      </select>
      <button className="main" disabled={busy || !known}>
        Note the absence
      </button>
    </form>
  );
}

/** What the plan that was pasted already breaks: the proposals do not make it worse. */
function Broken({ plan }: { plan: ReturnType<typeof planOf> }) {
  const { broken } = plan.state;
  if (!broken.length) {
    return null;
  }
  return (
    <details className="broken">
      <summary>
        {count(broken.length, "rule already broken", "rules already broken")} by this plan
      </summary>
      <p>The proposals do not mend them, but never add one.</p>
      <ul>
        {broken.slice(0, 50).map(({ rule, about }) => (
          <li key={rule + about.join()}>
            {plan.people.get(about[0] ?? "")?.name ??
              plan.state.volunteers
                .filter((one) => one.circle === about[0])
                .map((one) => one.name)
                .join(", ")}{" "}
            – {RULES[rule]}
          </li>
        ))}
      </ul>
    </details>
  );
}
