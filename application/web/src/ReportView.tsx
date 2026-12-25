// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useEffect, useRef, useState } from "react";

import type { Fault, Match, Report } from "./client";
import { type Face, isOnPage } from "./marks";
import { Sheet } from "./Sheet";
import { messageFor } from "./texts";

const KINDS = { "factur-x": "Factur-X", cii: "CII XML", ubl: "UBL XML" };

const STATES: Record<Match["state"], string> = {
  same: "Agree",
  different: "Contradiction",
  unclear: "Read again",
  missing: "Not found",
};

function count(number: number, one: string, many: string): string {
  return `${number} ${number > 1 ? many : one}`;
}

function verdict(report: Report): string {
  const parts = [
    report.errors ? count(report.errors, "fault to correct", "faults to correct") : "",
    report.warnings ? count(report.warnings, "point to check", "points to check") : "",
  ].filter(Boolean);
  return parts.join(", ") || "No fault found";
}

export function ReportView({
  report,
  name,
  onAgain,
  children,
}: {
  report: Report;
  name: string;
  onAgain: () => void;
  children?: ReactNode;
}) {
  const title = useRef<HTMLHeadingElement>(null);
  const [selected, setSelected] = useState(0);
  const [face, setFace] = useState<Face>(report.pages.length ? "recto" : "verso");
  const select = (index: number) => {
    setSelected(index);
    // The sheet turns over when only the other face has the place.
    if (report.faults[index]?.spots.length && !isOnPage(report, index)) {
      setFace("verso");
    }
  };
  useEffect(() => title.current?.focus({ preventScroll: true }), [report]);

  const done = report.checks.filter((check) => check.state !== "skipped");
  const skipped = report.checks.filter((check) => check.state === "skipped");
  const tone = report.errors ? "bad" : report.warnings ? "unsure" : "good";

  return (
    <article className="report">
      <header className="verdict">
        <p className="file">
          <span>{name}</span> {KINDS[report.kind]}
          {report.level && `, profile ${report.level}`}
        </p>
        <h1 ref={title} tabIndex={-1} className={tone}>
          {verdict(report)}
        </h1>
        {report.faults.length === 0 && (
          <p>
            The {done.length} checks made here passed. This is not a guarantee of conformity: see
            below what was not checked.
          </p>
        )}
        <div className="actions">
          <button type="button" onClick={onAgain}>
            Check another invoice
          </button>
          {report.faults.length > 0 && <Copy text={messageFor(report.faults, name)} />}
        </div>
      </header>

      {report.kind === "factur-x" && <Faces report={report} />}

      <div className="work">
        <section aria-labelledby="faults">
          <h2 id="faults">{report.faults.length ? "Corrections" : "Nothing to correct here"}</h2>
          <ol className="faults">
            {report.faults.map((fault, index) => (
              <Item
                key={`${fault.code}-${index}`}
                fault={fault}
                number={index + 1}
                selected={selected === index}
                onSelect={() => select(index)}
              />
            ))}
          </ol>
        </section>
        <Sheet
          report={report}
          face={face}
          onTurn={setFace}
          selected={selected}
          onSelect={setSelected}
        />
      </div>

      <section className="checks" aria-label="What was checked">
        <details>
          <summary>What was checked ({done.length})</summary>
          <ul>
            {done.map((check) => (
              <li key={check.code} className={check.state}>
                <code>{check.code}</code> {check.title}
                {check.state === "fault" && <em>: to review</em>}
              </li>
            ))}
          </ul>
        </details>
        <details>
          <summary>What was not checked</summary>
          <ul>
            {skipped.map((check) => (
              <li key={check.code}>
                <code>{check.code}</code> {check.title}: does not concern this file
              </li>
            ))}
            <li>The official XML schema and the order of the elements</li>
            <li>The lists of codes: units, countries, reasons of an exemption</li>
            <li>The French rules of the standard AFNOR XP Z12-012</li>
            <li>The PDF/A-3 format and its metadata</li>
            <li>Whether the companies exist, and their address in the directory</li>
            <li>The rules of the EXTENDED profile and of public buyers</li>
          </ul>
        </details>
      </section>

      {children}
    </article>
  );
}

function Copy({ text }: { text: string }) {
  const [state, setState] = useState<"" | "done" | "failed">("");
  return (
    <>
      <button
        type="button"
        className="second"
        onClick={() => {
          navigator.clipboard
            .writeText(text)
            .then(() => setState("done"))
            .catch(() => setState("failed"));
        }}
      >
        Copy the message for the maker of the tool
      </button>
      <span role="status" className="quiet">
        {state === "done" &&
          "Copied. It quotes the amounts and numbers of the faults: read it again before you send it."}
        {state === "failed" && "The browser refused. Select the text below:"}
      </span>
      {state === "failed" && <textarea readOnly rows={8} value={text} aria-label="Message" />}
    </>
  );
}

/** The heart of the page: what people read beside what machines read. */
function Faces({ report }: { report: Report }) {
  if (!report.has_text) {
    return (
      <p className="note">
        The page is an image, without any text to read: the two faces could not be compared.
      </p>
    );
  }
  return (
    <div className="scroll" role="region" aria-label="The two faces" tabIndex={0}>
      <table className="faces">
        <thead>
          <tr>
            <td />
            <th scope="col">Your customer reads</th>
            <th scope="col">Their software reads</th>
            <th scope="col">Verdict</th>
          </tr>
        </thead>
        <tbody>
          {report.matches.map((match) => (
            <tr key={match.term} className={match.state}>
              <th scope="row">{match.name}</th>
              <td className="recto" lang="fr">
                {match.seen[0]?.text ?? "—"}
              </td>
              <td className="verso">{match.verso}</td>
              <td className="state">{STATES[match.state]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Item({
  fault,
  number,
  selected,
  onSelect,
}: {
  fault: Fault;
  number: number;
  selected: boolean;
  onSelect: () => void;
}) {
  const spot = fault.spots[0];
  return (
    <li
      id={`fault-${number}`}
      className={`fault ${fault.level}${selected ? " selected" : ""}`}
      onClick={onSelect}
    >
      <h3>
        <button type="button" aria-pressed={selected}>
          <span className="number">{number}</span>
          {fault.title}
        </button>
      </h3>
      <p>{fault.what}</p>
      <p className="fix">
        <strong>{fault.level === "error" ? "To correct" : "To check"}</strong> {fault.fix}
      </p>
      {fault.quote && (
        <p className="quote" lang="fr">
          {fault.quote}
        </p>
      )}
      <details onClick={(event) => event.stopPropagation()}>
        <summary>For the developer</summary>
        <p>
          <code>{fault.code}</code>
        </p>
        {spot?.path ? (
          <ul className="places">
            {fault.spots.map((one) => (
              <li key={`${one.path}-${one.term}`}>
                <code>{one.path}</code>
                <span>
                  {one.term && `${one.term}, `}line {one.line}
                  {!one.value && ", absent"}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p>The whole file is concerned.</p>
        )}
      </details>
    </li>
  );
}
