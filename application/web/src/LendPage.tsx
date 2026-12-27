// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { type Availability, newId } from "./client";
import { between, long, period, plus, weekend } from "./days";
import { loanLink } from "./route";
import type { ScreenProps } from "./ShedPage";
import { Problem, Shelf, Stepper, Title, Why } from "./ui";
import { useAction } from "./useAction";
import { explain } from "./words";

/** "80 chairs and 2 tents from Friday to Monday": two days, some numbers, a name. */
export function LendPage({ shed, shedKey, names, call, reload }: ScreenProps) {
  const [days, setDays] = useState(() => weekend(shed.today, 0));
  const [wanted, setWanted] = useState<Record<string, number>>({});
  const [found, setFound] = useState<Availability>();
  const [problem, setProblem] = useState("");
  const [naming, setNaming] = useState(false);
  const [who, setWho] = useState({ borrower: "", contact: "", phone: "" });
  const { busy, error, run } = useAction(names);
  const [first, last] = days;

  useEffect(() => {
    let current = true;
    call<Availability>("GET", `/availability?first_day=${first}&last_day=${last}`).then(
      (answer) => {
        if (current) {
          setFound(answer);
          setProblem("");
        }
      },
      (refusal: unknown) => {
        if (current) {
          setProblem(explain(refusal));
        }
      },
    );
    return () => {
      current = false;
    };
    // Again when the shed changes: somebody else may have promised something.
  }, [call, first, last, shed]);

  const fresh = found?.first_day === first && found.last_day === last ? found : undefined;
  const lines = shed.items
    .filter((item) => wanted[item.id])
    .map((item) => ({ item_id: item.id, count: wanted[item.id] }));
  const free = Object.fromEntries((fresh?.items ?? []).map((one) => [one.item_id, one.free]));
  const enough = fresh && lines.every((line) => line.count <= (free[line.item_id] ?? 0));
  const summary = lines.map((line) => `${line.count} × ${names[line.item_id]}`).join(", ");

  // The same request keeps its id, so that sending it again makes one loan.
  const request = JSON.stringify({ ...who, first_day: first, last_day: last, lines });
  const id = useMemo(() => (request ? newId() : ""), [request]);

  function choose(day: string, side: 0 | 1) {
    if (!day) {
      return;
    }
    setDays(([from, to]) =>
      side === 0
        ? [day, to < day ? plus(day, between(from, to)) : to]
        : [day < from ? day : from, day],
    );
  }

  const chips: [string, [string, string]][] = [
    ["Today", [shed.today, shed.today]],
    ["This weekend", weekend(shed.today, 0)],
    ["The next one", weekend(shed.today, 1)],
  ];

  if (naming && lines.length > 0) {
    return (
      <form
        className="naming"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            try {
              await call("PUT", `/loans/${id}`, JSON.parse(request));
            } finally {
              await reload();
            }
            location.hash = loanLink(shedKey, id);
          });
        }}
      >
        <Title>For whom?</Title>
        <p className="ticket">
          <strong>{period(first, last)}</strong>
          {summary}
        </p>
        {error && <Problem>{error}</Problem>}
        <label>
          Association or service
          <input
            required
            maxLength={80}
            value={who.borrower}
            onChange={(event) => setWho({ ...who, borrower: event.target.value })}
          />
        </label>
        <label>
          Person to call <small>(optional)</small>
          <input
            maxLength={60}
            autoComplete="off"
            value={who.contact}
            onChange={(event) => setWho({ ...who, contact: event.target.value })}
          />
        </label>
        <label>
          Their phone <small>(optional)</small>
          <input
            type="tel"
            maxLength={24}
            pattern="[0-9+\(\). \-]*"
            autoComplete="off"
            value={who.phone}
            onChange={(event) => setWho({ ...who, phone: event.target.value })}
          />
        </label>
        <p className="hint">The name and the number are erased 30 days after the return.</p>
        <div className="dock">
          <button type="button" className="second" onClick={() => setNaming(false)}>
            Back
          </button>
          <button className="main" disabled={busy}>
            Promise
          </button>
        </div>
      </form>
    );
  }

  return (
    <>
      <Title>What is free?</Title>
      <fieldset className="days">
        <legend className="unseen">The days</legend>
        <div className="chips">
          {chips.map(([text, value]) => (
            <button
              key={text}
              type="button"
              aria-pressed={value[0] === first && value[1] === last}
              onClick={() => setDays(value)}
            >
              {text}
            </button>
          ))}
        </div>
        <label>
          From
          <input
            type="date"
            min={shed.today}
            value={first}
            onChange={(event) => choose(event.target.value, 0)}
          />
        </label>
        <label>
          To <small>(included)</small>
          <input
            type="date"
            min={shed.today}
            value={last}
            onChange={(event) => choose(event.target.value, 1)}
          />
        </label>
      </fieldset>
      {problem && <Problem>{problem}</Problem>}
      {shed.items.length === 0 && (
        <p className="empty">The shed is empty. First add what it holds in “Equipment”.</p>
      )}
      <ul className="items" aria-busy={!fresh}>
        {shed.items.map((item) => {
          const one = fresh?.items.find((answer) => answer.item_id === item.id);
          const count = wanted[item.id] ?? 0;
          const tight = one && one.free < one.stock ? one.days.indexOf(one.free) : -1;
          return (
            <li key={item.id} className={one && count > one.free ? "over" : undefined}>
              <h2>{item.name}</h2>
              <p className="number">
                <strong>{one ? one.free : "…"}</strong> <span>free of {item.stock}</span>
              </p>
              {one && <Shelf stock={one.stock} free={one.free} why={one.why} />}
              <Stepper
                label={item.name}
                value={count}
                max={item.stock}
                tens={item.stock >= 20}
                onChange={(value) => setWanted({ ...wanted, [item.id]: value })}
              />
              {one && count > one.free && (
                <p className="over" role="status">
                  {count - one.free} too many
                  {tight >= 0 && one.days.some((day) => day !== one.free)
                    ? ` on ${long(plus(first, tight))}.`
                    : "."}
                </p>
              )}
              {one && one.why.length > 0 && (
                <details>
                  <summary>Where are the others?</summary>
                  <Why why={one.why} href={(loan) => loanLink(shedKey, loan)} />
                </details>
              )}
            </li>
          );
        })}
      </ul>
      {lines.length > 0 && (
        <div className="dock">
          <p>
            <strong>{period(first, last)}</strong>
            <span>{summary}</span>
          </p>
          <button className="main" disabled={!enough} onClick={() => setNaming(true)}>
            For whom?
          </button>
        </div>
      )}
    </>
  );
}
