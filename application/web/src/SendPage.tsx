// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useRef, useState } from "react";

import type { Told } from "./client";
import type { Shared } from "./SitePage";
import { gather } from "./slim";
import { count, day } from "./stitches";
import { settle } from "./announce";
import { useAction } from "./hooks";
import { Field, Link, Problem, Title } from "./ui";

const LINES: [keyof Omit<Told, "number" | "components">, string, string][] = [
  ["returned", "fault came back", "faults came back"],
  ["new", "new fault", "new faults"],
  [
    "asked",
    "looks like a fault that is gone: you have to tell",
    "look like faults that are gone: you have to tell",
  ],
  ["fixed", "fault is corrected", "faults are corrected"],
  [
    "alike",
    "fault was recognised although the code changed",
    "faults were recognised although the code changed",
  ],
];

function Result({ told, secret }: { told: Told; secret: string }) {
  const lines = LINES.filter(([key]) => told[key].length > 0);
  return (
    <section className="note" aria-labelledby="told">
      <h2 id="told">Report {told.number} is saved</h2>
      {lines.length > 0 ? (
        <ul>
          {lines.map(([key, one, many]) => (
            <li key={key}>
              {count(told[key].length, one, many)}:{" "}
              {told[key].slice(0, 12).map((number, index) => (
                <span key={number}>
                  {index > 0 && ", "}
                  <Link to={{ name: "fault", secret, number }}>F-{number}</Link>
                </span>
              ))}
              {told[key].length > 12 && "…"}
            </li>
          ))}
        </ul>
      ) : (
        <p>Nothing changed since the previous report.</p>
      )}
      <p>
        <Link to={{ name: "site", secret }}>See all the faults</Link>
      </p>
    </section>
  );
}

async function parse(file: File): Promise<unknown> {
  try {
    return JSON.parse(await file.text());
  } catch {
    throw new Error(`“${file.name}” is not a JSON file.`);
  }
}

export function SendPage({ site, client, secret, reload }: Shared) {
  const input = useRef<HTMLInputElement>(null);
  const [page, setPage] = useState("");
  const [told, setTold] = useState<Told>();
  const { busy, error, run } = useAction();
  const removal = useAction();
  const last = site.reports.at(-1);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const files = [...(input.current?.files ?? [])];
    void run(async () => {
      const documents = await Promise.all(files.map(parse));
      const query = page.trim() ? `?page=${encodeURIComponent(page.trim())}` : "";
      const answer = await client.send<Told>(
        "POST",
        `/reports${query}`,
        JSON.stringify(gather(documents)),
      );
      setTold(answer);
      reload();
      settle(`Report ${answer.number} is saved.`);
    });
  };
  const remove = () => {
    if (window.confirm(`Remove report ${last?.number}? What it taught will be forgotten.`)) {
      void removal.run(async () => {
        await client.send("DELETE", "/reports/last");
        setTold(undefined);
        reload();
        settle("The last report is removed.");
      });
    }
  };
  return (
    <div className="page">
      <Title page="Send a report">Send a report</Title>
      {told && <Result told={told} secret={secret} />}
      <form onSubmit={submit}>
        <Field
          id="files"
          label="JSON files of axe-core, Lighthouse or pa11y"
          help="Choose the files of all the pages together: they make one report. Your browser first removes from them what is not used."
        >
          <input
            ref={input}
            id="files"
            type="file"
            aria-describedby="files-help"
            accept=".json,application/json"
            multiple
            required
          />
        </Field>
        <Field
          id="page"
          label="Page looked at (only if the file does not say it)"
          help="For the “json” format of pa11y. For example: /contact"
        >
          <input
            id="page"
            aria-describedby="page-help"
            value={page}
            maxLength={300}
            autoComplete="off"
            onChange={(event) => setPage(event.target.value)}
          />
        </Field>
        <button type="submit" disabled={busy}>
          {busy ? "Sending…" : "Send"}
        </button>
        <Problem>{error}</Problem>
      </form>

      <h2>How to get these files</h2>
      <p>
        Always look at the same pages: what is not looked at is never called corrected. These
        commands run on your computer, with Node.js.
      </p>
      <dl className="commands">
        <div>
          <dt>Lighthouse, one page</dt>
          <dd>
            <pre translate="no">
              {`npx lighthouse https://shop.example/ \\
  --only-categories=accessibility \\
  --output=json --output-path=home.json`}
            </pre>
          </dd>
        </div>
        <div>
          <dt>pa11y-ci, the pages of its configuration</dt>
          <dd>
            <code translate="no">npx pa11y-ci --json &gt; pages.json</code>
          </dd>
        </div>
        <div>
          <dt>axe-core, in your tests</dt>
          <dd>
            <code translate="no">JSON.stringify(await axe.run())</code>
          </dd>
        </div>
      </dl>
      {last && (
        <>
          <h2>If you made a mistake</h2>
          <p>
            The last one, report {last.number} of {day(last.taken_at)}, can be removed.
          </p>
          <p>
            <button type="button" className="quiet" disabled={removal.busy} onClick={remove}>
              Remove report {last.number}
            </button>
          </p>
          <Problem>{removal.error}</Problem>
        </>
      )}
    </div>
  );
}
