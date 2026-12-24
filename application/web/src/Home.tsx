// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type SubmitEvent, useState } from "react";

import { Client } from "./client";
import { keyIn, link } from "./route";
import { scaleOf } from "./scale";
import { t } from "./texts";
import { ErrorNote, Field } from "./ui";
import { useAction } from "./useData";
import { type Trip, Wake } from "./Wake";

// Drawn, not measured: the page says that it is an illustration.
const DRAWING: Trip[] = [
  {
    name: "3.0",
    shipped_on: "2026-03-10",
    supported_until: null,
    months: [{ month: "2026-08", severity: "medium", count: 1, open: 1 }],
  },
  {
    name: "2.2",
    shipped_on: "2025-02-01",
    supported_until: null,
    months: [
      { month: "2025-09", severity: "medium", count: 2, open: 0 },
      { month: "2026-04", severity: "critical", count: 4, open: 4 },
    ],
  },
  {
    name: "1.0",
    shipped_on: "2023-06-01",
    supported_until: "2025-10-01",
    months: [
      { month: "2024-01", severity: "low", count: 1, open: 0 },
      { month: "2024-11", severity: "high", count: 5, open: 0 },
      { month: "2026-02", severity: "high", count: 9, open: 9 },
    ],
  },
];

export function Home({ apiUrl, opened }: { apiUrl: string; opened: (key: string) => void }) {
  const [name, setName] = useState("");
  const [pasted, setPasted] = useState("");
  const [bad, setBad] = useState(false);
  const { busy, error, run } = useAction();

  const create = (space: string, example: boolean) =>
    run(async () => {
      const { key } = await new Client(apiUrl).createSpace(space);
      if (example) {
        await new Client(apiUrl, key).addExample();
      }
      opened(key);
      window.location.hash = link(key);
    });

  const open = (event: SubmitEvent) => {
    event.preventDefault();
    const key = keyIn(pasted);
    setBad(!key);
    if (key) {
      window.location.hash = link(key);
    }
  };

  const scale = scaleOf(
    DRAWING.map((trip) => trip.shipped_on),
    new Date("2026-12-24T12:00"),
  );

  return (
    <div className="home">
      <section className="hero">
        <h1>{t.homeTitle}</h1>
        <p className="lead">{t.homeText}</p>
        <figure>
          {DRAWING.map((trip) => (
            <div className="hero-lane" key={trip.name} aria-hidden="true">
              <span className="version-name">{trip.name}</span>
              <Wake trip={trip} scale={scale} />
            </div>
          ))}
          <figcaption>{t.illustration}</figcaption>
        </figure>
      </section>

      <div className="doors">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            create(name, false);
          }}
        >
          <h2>{t.createTitle}</h2>
          <Field label={t.createName} hint={t.createHint}>
            {(attributes) => (
              <input
                {...attributes}
                required
                maxLength={80}
                autoComplete="organization"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </Field>
          <button type="submit" className="primary" disabled={busy}>
            {t.create}
          </button>
        </form>
        <section>
          <h2>{t.tryTitle}</h2>
          <p>{t.tryText}</p>
          <button type="button" disabled={busy} onClick={() => create(t.example, true)}>
            {t.tryButton}
          </button>
        </section>
        <form onSubmit={open}>
          <h2>{t.openTitle}</h2>
          <Field label={t.openLabel}>
            {(attributes) => (
              <input
                {...attributes}
                required
                autoComplete="off"
                spellCheck={false}
                value={pasted}
                onChange={(event) => setPasted(event.target.value)}
              />
            )}
          </Field>
          {bad && <p role="alert">{t.openBad}</p>}
          <button type="submit">{t.open}</button>
        </form>
      </div>
      <ErrorNote code={error} />

      <ol className="steps">
        {t.homeSteps.map(([verb, text]) => (
          <li key={verb}>
            <strong>{verb}</strong> {text}
          </li>
        ))}
      </ol>
    </div>
  );
}
