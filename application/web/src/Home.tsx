// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { ApiError, type Client } from "./client";
import { keyIn, link } from "./route";
import { Field, NumberInput, WeekInput } from "./ui";
import { nextSeason } from "./weeks";
import { ERRORS } from "./words";

/** The idea in one drawing: a basket, and what it asks for, back to the sowing. */
function Backwards() {
  return (
    <figure className="backwards">
      <ol>
        <li className="step-basket">
          <b>W37</b>
          <span>40 baskets with 500 g of carrots</span>
        </li>
        <li className="step-harvest">
          <b>20 kg</b>
          <span>to harvest in that week</span>
        </li>
        <li className="step-growth">
          <b>13 weeks</b>
          <span>in the bed</span>
        </li>
        <li className="step-sow">
          <b>W24</b>
          <span>the sowing, and not later</span>
        </li>
      </ol>
      <figcaption>The basket decides, the sowing follows.</figcaption>
    </figure>
  );
}

export function Home({ client, gone }: { client: Client; gone: boolean }) {
  const [season] = useState(() => nextSeason(new Date()));
  const [farm, setFarm] = useState({ ...season, baskets: 40, beds: 30, bed_metres: 30 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [pasted, setPasted] = useState("");

  const open = async (create: () => Promise<{ secret: string }>, tab?: "season") => {
    setBusy(true);
    setError("");
    try {
      location.hash = link((await create()).secret, tab);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.code : "unknown");
      setBusy(false);
    }
  };
  const number = (name: "baskets" | "beds" | "bed_metres", min: number, max: number) => ({
    value: farm[name],
    min,
    max,
    onValue: (value: number) => setFarm((now) => ({ ...now, [name]: value })),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void open(() => client.create(farm));
  };

  return (
    <>
      <section className="hero">
        <div>
          <h1>Start from the basket, go back to the sowing.</h1>
          <p className="lead">
            You promise forty baskets a week, from May to November. Rebours (from the French{" "}
            <i lang="fr">à rebours</i>, backwards) calculates what must be sown, when, and on how
            many beds. It shows the weeks when the basket will be thin, while there is still time.
          </p>
          <p className="actions">
            <button
              type="button"
              className="main"
              disabled={busy}
              onClick={() => void open(client.example)}
            >
              Open the example
            </button>
            <a href="#start">Start my plan</a>
          </p>
          <p className="note">
            The example: an invented farm in the middle of July, with one late sowing and beans that
            the slugs ate.
          </p>
          {gone && <p className="warning">{ERRORS.unknown_link}</p>}
          {error && (
            <p className="warning" role="alert">
              {ERRORS[error] ?? ERRORS.unknown}
            </p>
          )}
        </div>
        <Backwards />
      </section>

      <section className="start" id="start">
        <h2>Start a plan</h2>
        <form onSubmit={submit}>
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
                  onValue={(first) =>
                    setFarm((now) => (first <= now.last ? { ...now, first } : now))
                  }
                />
              )}
            </Field>
            <Field label="Last basket">
              {(ids) => (
                <WeekInput
                  {...ids}
                  value={farm.last}
                  min={farm.first}
                  onValue={(last) => setFarm((now) => (last >= now.first ? { ...now, last } : now))}
                />
              )}
            </Field>
            <Field label="Beds outside">
              {(ids) => <NumberInput {...ids} {...number("beds", 0, 100)} />}
            </Field>
            <Field label="Length of a bed (m)">
              {(ids) => <NumberInput {...ids} {...number("bed_metres", 3, 200)} />}
            </Field>
          </div>
          <button type="submit" className="main" disabled={busy}>
            Create the plan
          </button>
        </form>
        <p className="note">
          No account. You get a secret link: it is the only key, keep it. No address and no name of
          a person is asked.
        </p>
        <form
          className="again"
          onSubmit={(event) => {
            event.preventDefault();
            const key = keyIn(pasted);
            if (key) {
              location.hash = link(key);
            } else {
              setError("unknown_link");
            }
          }}
        >
          <Field label="Find a plan again: paste its link">
            {(ids) => (
              <input
                {...ids}
                type="text"
                autoComplete="off"
                spellCheck={false}
                maxLength={300}
                value={pasted}
                onChange={(event) => setPasted(event.target.value)}
              />
            )}
          </Field>
          <button type="submit">Open</button>
        </form>
      </section>

      <section className="limits">
        <h2>What this is not</h2>
        <ul>
          <li>
            <strong>Not a guarantee.</strong> The yields and the durations at the start are public
            averages, far from your farm. <a href="#/sources">Their sources</a> are given, and each
            value can be corrected.
          </li>
          <li>
            <strong>Not a management software.</strong> No orders, no traceability, no accounts: a
            plan, its consequences, and a sheet for the wall.
          </li>
        </ul>
      </section>
    </>
  );
}
