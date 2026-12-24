// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type DragEvent, useRef, useState } from "react";

/** Up to a year of weekly files, twice. */
export const MAX_FILES = 120;

/** The day of the drawing: a machine that waits for the cheap hours. */
function Strip() {
  return (
    <div className="strip" aria-hidden="true">
      <div className="strip-hours">
        <span className="strip-night" />
        <span className="strip-block from">19:00</span>
        <span className="strip-block to">22:00</span>
      </div>
      <div className="strip-legend">
        <span>noon</span>
        <span>18:00</span>
        <span>midnight</span>
        <span>6:00</span>
      </div>
    </div>
  );
}

export function FilePicker({
  label,
  onFiles,
  busy,
}: {
  label: string;
  onFiles: (files: File[]) => void;
  busy: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    if (!busy) onFiles([...event.dataTransfer.files]);
  };
  return (
    <div
      className={`drop${over ? " over" : ""}`}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <input
        ref={input}
        className="sr-only"
        id="files"
        type="file"
        multiple
        accept=".xlsx,.csv,.txt"
        disabled={busy}
        onChange={(event) => {
          onFiles([...(event.target.files ?? [])]);
          event.target.value = "";
        }}
      />
      <label htmlFor="files" className="button">
        {busy ? "Reading…" : label}
      </label>
      <p>or drop them here. Your browser reads them, and they never leave it.</p>
    </div>
  );
}

export function Home({
  busy,
  onFiles,
  onDemo,
}: {
  busy: boolean;
  onFiles: (files: File[]) => void;
  onDemo: (kind: "year" | "five") => void;
}) {
  return (
    <>
      <section className="hero">
        <h1>What if the laundry waited until 22:00?</h1>
        <p className="lead">
          Replay your year of electricity in France, half-hour by half-hour. See what each regulated
          tariff would have cost, and above all what moving a single habit would have changed: the
          water heater, the car, the washing machine.
        </p>
        <Strip />
        <div className="actions">
          <button type="button" className="button" disabled={busy} onClick={() => onDemo("year")}>
            Open the example
          </button>
          <FilePicker label="Choose my files" busy={busy} onFiles={onFiles} />
        </div>
      </section>

      <section className="steps">
        <h2>Five files instead of fifty-two</h2>
        <p>
          Enedis, which runs the network, only gives the load curve (
          <span lang="fr">courbe de charge</span>) seven days at a time: a year takes 52 downloads
          from your account. Décalage makes do with five.
        </p>
        <ol>
          <li>
            <strong>A year of daily energy</strong> (<span lang="fr">énergie quotidienne</span>), in
            one file. It gives the exact total of each day.
          </li>
          <li>
            <strong>Four weeks of the load curve</strong>, one per season. They show at what hours
            you use electricity. The other days are estimated from them, and the page says by how
            much it is wrong.
          </li>
          <li>
            If you have more weeks, or an older file of a year, give them all: what is measured
            replaces what is estimated.
          </li>
        </ol>
        <p>
          The recording of the hourly consumption must be turned on in your Enedis account, and
          holds nothing from before that day.{" "}
          <button type="button" className="quiet" disabled={busy} onClick={() => onDemo("five")}>
            See the example with five files
          </button>
        </p>
      </section>

      <section>
        <h2>What your curve says about you stays with you</h2>
        <p>
          A load curve shows when you sleep, when you leave, when the home is empty. So everything
          is counted in this page. The server only gives the prices and the colours of the Tempo
          days. It receives nothing, unless you choose to keep a summary: totals by month, without
          any hour or day of your curve.
        </p>
      </section>
    </>
  );
}
