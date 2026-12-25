// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { settle } from "./announce";
import type { Client, Fault, Site } from "./client";
import { sort } from "./export";
import { count, day } from "./stitches";
import { Legend, Thread } from "./Thread";
import { useAction } from "./hooks";
import { FaultTitle, Link, Problem, Title } from "./ui";
import { IMPACTS, REASONS, wordsOf } from "./who";

export interface Shared {
  site: Site;
  client: Client;
  secret: string;
  owner: boolean;
  /** Where the api is, for the commands to copy. */
  apiUrl: string;
  reload: () => void;
}

/** What is worth saying of a fault beside its thread. */
function signs(fault: Fault): string[] {
  const found = [];
  if (fault.state === "returned") {
    found.push(fault.returns > 1 ? `Back again, ${fault.returns} times` : "Back again");
  }
  if (fault.contradicted && fault.state !== "fixed") {
    found.push("Said to be corrected, but still there");
  }
  if (fault.state === "claimed") {
    found.push("Said to be corrected, for the next report to check");
  }
  if (fault.asked_by.length > 0) {
    found.push("A question waits for your answer");
  }
  if (fault.since === "rule") {
    found.push("This rule had never been checked before");
  }
  if (fault.since === "page") {
    found.push("These pages had never been looked at before");
  }
  if (fault.since === "person") {
    found.push("Found by a person");
  }
  return found;
}

function Row({ fault, site, secret }: { fault: Fault; site: Site; secret: string }) {
  const { who } = wordsOf(fault);
  const closed = fault.state === "fixed" || fault.state === "dismissed";
  return (
    <li className={`fault ${fault.state}`}>
      <div>
        <h3>
          <Link to={{ name: "fault", secret, number: fault.number }}>
            <FaultTitle fault={fault} />
          </Link>{" "}
          <span className="where">
            <span className="unseen">in </span>
            <code translate="no">{fault.component || "page"}</code>
          </span>
        </h3>
        {!closed && who && (
          <p className="who">
            {fault.state === "doubt" && "If confirmed:  "}
            {who}
          </p>
        )}
        {fault.reason && <p className="who">Reason: {fault.reason}</p>}
        <p className="facts">
          <span>F-{fault.number}</span>
          {!closed && fault.impact && (
            <span className={`impact ${fault.impact}`}>{IMPACTS[fault.impact]}</span>
          )}
          {!closed && (
            <span>
              {fault.rule ? `${count(fault.occurrences, "occurrence")} on ` : "on "}
              {count(fault.open_pages, "page")}
            </span>
          )}
          {!closed && fault.closed_pages > 0 && (
            <span>corrected on {count(fault.closed_pages, "other page")}</span>
          )}
          {fault.state === "fixed" && fault.fixed_at && <span>on {day(fault.fixed_at)}</span>}
          {fault.looks > 1 && <span>recognised although the code changed</span>}
          {signs(fault).map((sign) => (
            <strong key={sign}>{sign}</strong>
          ))}
        </p>
      </div>
      {/* No report says anything of what a person found. */}
      {fault.rule && <Thread thread={fault.thread} reports={site.reports} />}
    </li>
  );
}

const SHOWN = 30;

function Rows({ faults, ...rest }: { faults: Fault[]; site: Site; secret: string }) {
  const [limit, setLimit] = useState(SHOWN);
  return (
    <>
      <ul className="faults">
        {faults.slice(0, limit).map((fault) => (
          <Row key={fault.number} fault={fault} {...rest} />
        ))}
      </ul>
      {faults.length > limit && (
        <button type="button" onClick={() => setLimit(limit + SHOWN)}>
          Show more ({count(faults.length - limit, "fault")})
        </button>
      )}
    </>
  );
}

function Question({ fault, site, client, secret, owner, reload }: Shared & { fault: Fault }) {
  const { busy, error, run } = useAction();
  const maybe = fault.maybe!;
  const other = site.faults.find((one) => one.number === maybe.number);
  if (!other) {
    return null;
  }
  const answer = (same: boolean) =>
    run(async () => {
      await client.send("POST", `/faults/${fault.number}/likeness`, { number: maybe.number, same });
      reload();
      settle(same ? "Noted: it is the same fault." : "Noted: they are two faults.");
    });
  const reasons = maybe.reasons.map((reason) => REASONS[reason]).filter(Boolean);
  return (
    <li className="question">
      <h3>
        <FaultTitle fault={fault} />: is it the same fault?
      </h3>
      <dl>
        {[other, fault].map((one, index) => (
          <div key={one.number}>
            <dt>{index === 0 ? "Gone" : "Appeared"}</dt>
            <dd>
              <Link to={{ name: "fault", secret, number: one.number }}>F-{one.number}</Link>{" "}
              <code translate="no">{one.component}</code>
              <Thread thread={one.thread} reports={site.reports} />
            </dd>
          </div>
        ))}
      </dl>
      <p>
        {reasons.length > 0 && <>They share {reasons.join(", ")}. </>}
        This is not enough to be sure, so F-{other.number} is not counted as corrected.
      </p>
      {owner && (
        <p className="actions">
          <button type="button" disabled={busy} onClick={() => void answer(true)}>
            Yes, the same
            <span className="unseen">
              : F-{fault.number} and F-{other.number}
            </span>
          </button>
          <button
            type="button"
            className="quiet"
            disabled={busy}
            onClick={() => void answer(false)}
          >
            No, two faults
            <span className="unseen">
              : F-{fault.number} and F-{other.number}
            </span>
          </button>
        </p>
      )}
      <Problem>{error}</Problem>
    </li>
  );
}

export function SitePage(shared: Shared) {
  const { site, secret, owner } = shared;
  const { questions, open, doubts, fixed, dismissed } = sort(site);
  const last = site.reports.at(-1);
  const seen = open.reduce((sum, fault) => sum + fault.occurrences, 0);
  const list = { site, secret };
  return (
    <div className="page">
      <Title page={site.name}>{site.name}</Title>
      {site.example && (
        <p className="note">
          Example: this site does not exist. Its four reports come from axe-core, which read four
          versions of a small site made for this. Between the first and the second, all the code was
          rewritten.
        </p>
      )}
      {last ? (
        <p className="state">
          In the report of {day(last.taken_at)}, <b>{count(open.length, "fault")} to correct</b>
          {seen > open.length && <> for {count(seen, "occurrence")}</>}.{" "}
          <b>{fixed.length} corrected</b>, with proof.
          {doubts.length + questions.length > 0 && (
            <>
              {" "}
              <b>{count(doubts.length + questions.length, "point")}</b> for a person to settle.
            </>
          )}
        </p>
      ) : (
        <p className="state">No report yet.</p>
      )}
      {!last && owner && (
        <p>
          <Link to={{ name: "send", secret }} className="button">
            Send the first report
          </Link>
        </p>
      )}
      {last && <Legend />}

      {questions.length > 0 && (
        <section aria-labelledby="questions">
          <h2 id="questions">The same one, or another?</h2>
          <ul className="questions">
            {questions.map((fault) => (
              <Question key={fault.number} fault={fault} {...shared} />
            ))}
          </ul>
        </section>
      )}
      {(open.length > 0 || last) && (
        <section aria-labelledby="open">
          <h2 id="open">To correct</h2>
          {open.length > 0 ? (
            <Rows faults={open} {...list} />
          ) : (
            <p>
              Nothing that the tools can see. This does not mean that the site is accessible:{" "}
              <Link to={{ name: "summary", secret }}>see what no tool looked at</Link>.
            </p>
          )}
        </section>
      )}
      {doubts.length > 0 && (
        <section aria-labelledby="doubts">
          <h2 id="doubts">Only a person can tell</h2>
          <p>
            The tool found these elements and could not judge them. Look at them, then say what you
            saw.
          </p>
          <Rows faults={doubts} {...list} />
        </section>
      )}
      {fixed.length > 0 && (
        <section aria-labelledby="fixed">
          <h2 id="fixed">Corrected</h2>
          <Rows faults={fixed} {...list} />
        </section>
      )}
      {dismissed.length > 0 && (
        <section aria-labelledby="dismissed">
          <h2 id="dismissed">Set aside</h2>
          <Rows faults={dismissed} {...list} />
        </section>
      )}
    </div>
  );
}
