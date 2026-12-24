// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import { checkFile, deleteLog, fetchLog, type Log, type Report } from "./client";
import { DropZone } from "./DropZone";
import { ReportView } from "./ReportView";
import { rowsOf } from "./rows";
import { SAMPLE } from "./sample";
import { explain } from "./texts";

const day = (at: string) =>
  new Date(at).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

export function SamplePage() {
  return (
    <article className="log">
      <p className="note">
        A sample, with an invented tool. <a href="#/">Open yours from the first page</a>
      </p>
      <h1>{SAMPLE.name}</h1>
      <Faults log={SAMPLE} />
    </article>
  );
}

export function LogPage({ apiUrl, secret }: { apiUrl: string; secret: string }) {
  const [log, setLog] = useState<Log>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState("");
  const [result, setResult] = useState<{ report: Report; name: string }>();

  const load = useCallback(
    () =>
      fetchLog(apiUrl, secret)
        .then(setLog)
        .catch((problem: unknown) => setError(explain(problem))),
    [apiUrl, secret],
  );
  useEffect(() => void load(), [load]);

  const run = async (file: File) => {
    setBusy(true);
    setError("");
    try {
      const report = await checkFile(apiUrl, file, { key: secret, version });
      setResult({ report, name: file.name });
      window.scrollTo(0, 0);
      await load();
    } catch (problem) {
      setError(explain(problem));
    } finally {
      setBusy(false);
    }
  };

  if (result) {
    return (
      <>
        <p className="note">The codes of the faults are in the logbook “{log?.name}”.</p>
        <ReportView {...result} onAgain={() => setResult(undefined)} />
      </>
    );
  }
  if (!log) {
    return (
      <>
        <h1>Logbook</h1>
        <p role="alert">{error || "Opening the logbook…"}</p>
      </>
    );
  }

  return (
    <article className="log">
      <h1>{log.name}</h1>
      <p className="note">
        <strong>Keep the address of this page.</strong> It is the only key of the logbook: whoever
        has it can do everything here, and a lost address cannot be found again. Without a visit,
        the logbook is deleted after{" "}
        {new Date(log.deleted_on).toLocaleDateString("en-GB", { dateStyle: "long" })}.
      </p>
      <Faults log={log} />
      <section aria-labelledby="add">
        <h2 id="add">Add a check</h2>
        <label className="version">
          Version of the tool (optional)
          <input
            value={version}
            maxLength={40}
            pattern="[A-Za-z0-9._+\-]*"
            placeholder="2.4"
            autoComplete="off"
            onChange={(event) => setVersion(event.target.value.replace(/[^A-Za-z0-9._+-]/g, ""))}
          />
        </label>
        <DropZone busy={busy} onFile={(file) => void run(file)} />
        <p className="alert" role="alert">
          {error}
        </p>
      </section>
      <Pipeline apiUrl={apiUrl} />
      <Remove apiUrl={apiUrl} secret={secret} onError={setError} />
    </article>
  );
}

function Faults({ log }: { log: Log }) {
  const { checks, rows } = rowsOf(log);
  if (!checks.length) {
    return <p>The logbook is empty. Add a first invoice below.</p>;
  }
  return (
    <section aria-labelledby="back">
      <h2 id="back">The faults that come back</h2>
      {rows.length === 0 && <p>No fault in the last {checks.length} checks.</p>}
      {rows.length > 0 && (
        <div className="scroll" role="region" aria-label="Faults by check" tabIndex={0}>
          <table className="strip">
            <thead>
              <tr>
                <th scope="col">Fault</th>
                {checks.map((check) => (
                  <th scope="col" key={check.id}>
                    <span>{check.version || "—"}</span>
                    <small>{day(check.at)}</small>
                  </th>
                ))}
                <th scope="col">Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.code} className={`${row.level}${row.gone ? " gone" : ""}`}>
                  <th scope="row">
                    {row.title} <code>{row.code}</code>
                  </th>
                  {row.cells.map((cell, index) => (
                    <td key={checks[index]?.id}>
                      <span className={cell ? "hit" : "miss"}>{cell ? "yes" : "no"}</span>
                    </td>
                  ))}
                  <td className="sum">
                    {row.count} of {checks.length}
                    {row.gone && <small>not seen since {row.gone}</small>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Pipeline({ apiUrl }: { apiUrl: string }) {
  const url = `${apiUrl || window.location.origin}/api/recto/log/checks`;
  const command = [
    `curl --silent --data-binary @invoice.pdf \\`,
    `  --header "Authorization: Bearer $RECTO_KEY" \\`,
    `  "${url}?version=2.4&brief=true" | jq --exit-status '.errors == 0'`,
  ].join("\n");
  return (
    <section aria-labelledby="pipeline">
      <h2 id="pipeline">From your tests</h2>
      <p>
        The command fails when a fault is left to correct. <code>RECTO_KEY</code> is the end of the
        address of this page, after <code>#/log/</code>: keep it in the secrets of your test tool.
      </p>
      <pre tabIndex={0}>{command}</pre>
    </section>
  );
}

function Remove({
  apiUrl,
  secret,
  onError,
}: {
  apiUrl: string;
  secret: string;
  onError: (text: string) => void;
}) {
  const [sure, setSure] = useState(false);
  return (
    <section className="remove">
      {sure ? (
        <p>
          The whole logbook will be deleted, for good.{" "}
          <button
            type="button"
            className="danger"
            onClick={() =>
              void deleteLog(apiUrl, secret)
                .then(() => {
                  window.location.hash = "#/";
                })
                .catch((problem: unknown) => onError(explain(problem)))
            }
          >
            Delete the logbook
          </button>{" "}
          <button type="button" className="second" onClick={() => setSure(false)}>
            Keep it
          </button>
        </p>
      ) : (
        <button type="button" className="second" onClick={() => setSure(true)}>
          Delete this logbook…
        </button>
      )}
    </section>
  );
}
