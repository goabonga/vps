// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Fault, Site } from "./client";
import { coverage, criterion, DISCLAIMER, sort, toCsv, tools, toText } from "./export";
import rgaa from "./rgaa.json";
import { count, day } from "./stitches";
import { FaultTitle, Title } from "./ui";
import { PROOFS, wordsOf } from "./who";

function save(name: string, type: string, content: string) {
  const address = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  URL.revokeObjectURL(address);
}

function Lines({
  id,
  title,
  faults,
  say,
}: {
  id: string;
  title: string;
  faults: Fault[];
  say: (fault: Fault) => string;
}) {
  if (faults.length === 0) {
    return null;
  }
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>
        {title} ({faults.length})
      </h2>
      <ul className="lines">
        {faults.map((fault) => (
          <li key={fault.number}>
            <b>
              F-{fault.number}, <FaultTitle fault={fault} />
            </b>{" "}
            in <code translate="no">{fault.component || "the page"}</code>. {say(fault)}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SummaryPage({ site }: { site: Site }) {
  const { open, doubts, questions, fixed, dismissed } = sort(site);
  const { touched, untouched } = coverage(site);
  const last = site.reports.at(-1);
  const today = new Date().toISOString();
  const file = `reprise-${today.slice(0, 10)}`;
  const known = (fault: Fault) =>
    [
      `${count(fault.open_pages, "page")}.`,
      wordsOf(fault).who,
      fault.rgaa.length > 0 && `RGAA ${fault.rgaa.join(", ")}.`,
      fault.state === "claimed" && "Said to be corrected, not checked yet.",
    ]
      .filter(Boolean)
      .join(" ");
  return (
    <div className="page summary">
      <Title page="State of the work">State of the work on {day(today)}</Title>
      <p className="note">
        <strong>{DISCLAIMER}</strong> It may help you to write the list of what is not accessible in
        a statement; you write it, and you answer for it.
      </p>
      <p className="actions unprinted">
        <button type="button" onClick={() => window.print()}>
          Print
        </button>
        <button
          type="button"
          className="quiet"
          onClick={() => save(`${file}.md`, "text/markdown", toText(site, today))}
        >
          Download the text
        </button>
        <button
          type="button"
          className="quiet"
          onClick={() => save(`${file}.csv`, "text/csv", toCsv(site))}
        >
          Download the spreadsheet (CSV)
        </button>
      </p>
      <section aria-labelledby="looked">
        <h2 id="looked">What was looked at</h2>
        {last ? (
          <p>
            {count(site.reports.length, "report")}, the last one on {day(last.taken_at)}, with{" "}
            {tools(site).join(", ")}. {count(site.pages.length, "page")} in all:{" "}
            <span translate="no">{site.pages.map((page) => page.path).join(", ")}</span>.
          </p>
        ) : (
          <p>No report yet.</p>
        )}
      </section>
      <Lines id="known" title="Known faults, not corrected" faults={open} say={known} />
      <Lines id="human" title="To be checked by a person" faults={doubts} say={known} />
      <Lines
        id="unsure"
        title="Maybe the same as others"
        faults={questions}
        say={(fault) => `To compare with F-${fault.maybe!.number}.`}
      />
      <Lines
        id="done"
        title="Corrected"
        faults={fixed}
        say={(fault) => PROOFS[fault.proof ?? "absent"]}
      />
      <Lines id="aside" title="Set aside" faults={dismissed} say={(fault) => fault.reason} />
      <section aria-labelledby="blind">
        <h2 id="blind">What the tools did not look at</h2>
        <p>
          The RGAA 4.1, the French accessibility standard, has 106 criteria. The rules that were run
          are about <b>{count(touched.length, "criterion", "criteria")}</b>, most often in part
          only. About <b>the {untouched.length} others</b>, no tool said anything.
          {site.reports.some((report) => report.criteria.length === 0) &&
            " Not every tool says which criteria it is about: this count may be too low."}
        </p>
        <details>
          <summary>The criteria of which no tool spoke, in our words</summary>
          {rgaa.themes.map((theme, index) => {
            const mine = untouched.filter((one) => one.startsWith(`${index + 1}.`));
            return (
              mine.length > 0 && (
                <div key={theme}>
                  <h3>{theme}</h3>
                  <ul>
                    {mine.map((one) => (
                      <li key={one}>
                        <b>{one}</b> {criterion(one)}
                      </li>
                    ))}
                  </ul>
                </div>
              )
            );
          })}
        </details>
      </section>
    </div>
  );
}
