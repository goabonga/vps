// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { createClient } from "./client";
import type { AppConfig } from "./config";
import { hashOf } from "./route";
import { Legend, Thread } from "./Thread";
import { useAction } from "./hooks";
import { Field, Problem, Title } from "./ui";

const LIVES: [string, string, string][] = [
  [
    "xxxo",
    "Corrected, and proved",
    "The rule was checked again, on the same pages, and it refuses nothing any more.",
  ],
  [
    "xoxx",
    "Back again",
    "The fault had been corrected, then a release brought it back. It keeps its number and its history.",
  ],
  [
    "xx..",
    "Not looked at",
    "The page was missing from the last reports: Reprise does not say that it is corrected.",
  ],
];

export function Home({ config }: { config: AppConfig }) {
  const [name, setName] = useState("");
  const example = useAction();
  const creation = useAction();
  const open = async (path: string, body?: unknown) => {
    const { secret } = await createClient(config.apiUrl, "").send<{ secret: string }>(
      "POST",
      path,
      body,
    );
    window.location.hash = hashOf({ name: "site", secret });
  };
  return (
    <div className="home">
      <section className="cloth">
        <Title page="Follow accessibility faults">
          A fault is only corrected once the next report proves it.
        </Title>
        <p className="lead">
          Reprise follows the accessibility faults of a site from report to report. It recognises
          the same fault after the code has changed, ties it to the component that causes it, and
          says who cannot do what.
        </p>
        <p>
          <button
            type="button"
            className="main"
            disabled={example.busy}
            onClick={() => void example.run(() => open("/example"))}
          >
            {example.busy ? "Opening…" : "Open the example"}
          </button>
        </p>
        <p className="help">
          An invented stationery shop and its four reports, erased after 7 days.
        </p>
        <Problem>{example.error}</Problem>
      </section>

      <section className="page" aria-labelledby="threads">
        <h2 id="threads">Each fault has its thread</h2>
        <p>
          One mark for each report. While the fault is there, the stitches are loose; once it is
          corrected, the thread is whole.
        </p>
        <ul className="lives">
          {LIVES.map(([thread, title, words]) => (
            <li key={thread}>
              <Thread thread={thread} reports={[]} />
              <h3>{title}</h3>
              <p>{words}</p>
            </li>
          ))}
        </ul>
        <Legend />
      </section>

      <section className="page" aria-labelledby="start">
        <h2 id="start">Follow a site</h2>
        <p>
          Your tools visit the site, Reprise does not: you send the JSON files of axe-core,
          Lighthouse or pa11y, and what you found yourself.
        </p>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void creation.run(() => open("/sites", { name }));
          }}
        >
          <Field
            id="name"
            label="Name of the site"
            help="There is no account: you get a secret link. Keep it, nobody can find it again."
          >
            <input
              id="name"
              aria-describedby="name-help"
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={80}
              required
              autoComplete="off"
            />
          </Field>
          <button type="submit" disabled={creation.busy}>
            Follow this site
          </button>
          <Problem>{creation.error}</Problem>
        </form>
      </section>

      <section className="page" aria-labelledby="limits">
        <h2 id="limits">What Reprise does not do</h2>
        <ul>
          <li>It visits no site, and calls no address found in a report.</li>
          <li>
            It does not say that a site conforms to anything. Tools only see some of the faults, and
            the rest takes a person.
          </li>
          <li>It does not replace an audit, nor an accessibility statement.</li>
          <li>
            It does not keep your files: only, for each fault, an extract of the code without the
            email addresses, the long numbers and the values of the fields.
          </li>
        </ul>
      </section>
    </div>
  );
}
