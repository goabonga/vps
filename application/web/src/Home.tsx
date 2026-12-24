// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { checkFile, createLog, fetchExample, type Report } from "./client";
import { DropZone } from "./DropZone";
import { ReportView } from "./ReportView";
import { explain } from "./texts";

const EXAMPLES = [
  {
    file: "workshop-to-correct.pdf",
    title: "The invoice of a cabinetmaker",
    text: "The PDF looks perfect. The XML forgets the advance and keeps the old IBAN.",
  },
  {
    file: "caterer.xml",
    title: "The XML of a caterer",
    text: "One cent too many, a VAT number copied wrong, a country that is absent.",
  },
  {
    file: "workshop-corrected.pdf",
    title: "The cabinetmaker, once corrected",
    text: "The same invoice, when its two faces agree.",
  },
];

export function Home({ apiUrl }: { apiUrl: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ report: Report; name: string }>();

  const run = async (name: string, read: () => Promise<Blob>) => {
    setBusy(true);
    setError("");
    try {
      setResult({ report: await checkFile(apiUrl, await read()), name });
      window.scrollTo(0, 0);
    } catch (problem) {
      setError(explain(problem));
    } finally {
      setBusy(false);
    }
  };

  if (result) {
    return (
      <ReportView {...result} onAgain={() => setResult(undefined)}>
        <Follow apiUrl={apiUrl} />
      </ReportView>
    );
  }

  return (
    <>
      <section className="hero">
        <div>
          <h1>Your invoice has two faces. Do they say the same thing?</h1>
          <p className="lead">
            Your customer reads the PDF. Their software reads the XML hidden inside, and that is
            what pays. Drop a French electronic invoice: each fault is shown and explained in plain
            words, with the way to correct it.
          </p>
          <DropZone busy={busy} onFile={(file) => void run(file.name, async () => file)} />
          <p className="alert" role="alert">
            {error}
          </p>
          <p className="quiet">
            The file is read in memory, then forgotten. Nothing of it is kept.
          </p>
        </div>
        <div className="slips" aria-hidden="true">
          <div className="slip slip-verso">
            <span>&lt;ram:DuePayableAmount&gt;</span>
            <b>1824.00</b>
          </div>
          <div className="slip slip-recto">
            <span>Amount due</span>
            <b>1,324.00 €</b>
          </div>
        </div>
      </section>

      <section aria-labelledby="examples">
        <h2 id="examples">No invoice at hand?</h2>
        <ul className="examples">
          {EXAMPLES.map((example) => (
            <li key={example.file}>
              <button
                type="button"
                disabled={busy}
                onClick={() => void run(example.file, () => fetchExample(apiUrl, example.file))}
              >
                <strong>{example.title}</strong>
                <span>{example.text}</span>
              </button>
            </li>
          ))}
        </ul>
        <p className="quiet">
          The companies of these examples are invented. The PDF has the French words of a French
          invoice: <span lang="fr">Net à payer</span> is the amount due, and{" "}
          <span lang="fr">Acompte versé</span> is the advance paid.
        </p>
      </section>

      <section aria-labelledby="limits" className="columns">
        <div>
          <h2 id="limits">What this page does not do</h2>
          <p>
            It is not an approved platform, sends no invoice and guarantees no conformity. It checks
            a part of the rules of the standard EN 16931, not all of them: the list comes with each
            result. A platform may refuse an invoice that passes here.
          </p>
        </div>
        <div>
          <h2>Do you write an invoicing tool?</h2>
          <p>
            A logbook keeps the codes of the faults, version after version, and never the invoices.
            Your tests can fill it too, with one command.
          </p>
          <p>
            <a href="#/sample-log">See a sample logbook</a>
          </p>
          <NewLog apiUrl={apiUrl} />
        </div>
      </section>
    </>
  );
}

function Follow({ apiUrl }: { apiUrl: string }) {
  return (
    <section className="follow" aria-labelledby="follow">
      <h2 id="follow">Does this fault come back on each invoice?</h2>
      <p>
        Open a logbook for the tool that makes them. It only keeps the codes of the faults, with the
        date, the format and the version of the tool.
      </p>
      <NewLog apiUrl={apiUrl} />
    </section>
  );
}

function NewLog({ apiUrl }: { apiUrl: string }) {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  return (
    <form
      className="inline"
      onSubmit={(event) => {
        event.preventDefault();
        setBusy(true);
        setError("");
        createLog(apiUrl, name)
          .then((key) => {
            window.location.hash = `#/log/${key}`;
          })
          .catch((problem: unknown) => {
            setError(explain(problem));
            setBusy(false);
          });
      }}
    >
      <label>
        Name of the tool
        <input
          value={name}
          maxLength={80}
          required
          autoComplete="off"
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <button type="submit" disabled={busy}>
        Open a logbook
      </button>
      <p className="alert" role="alert">
        {error}
      </p>
    </form>
  );
}
