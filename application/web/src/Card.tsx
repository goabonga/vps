// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { download, officialOf } from "./calendar";
import type { Choice, Finding, Level, Notice } from "./client";
import { count, dayOf, euros, gathered, hasQuote, hourOf, sentence, taskOf, TERMS } from "./words";

const MARKS: Record<Level, { sign: string; name: string }> = {
  ok: { sign: "✓", name: "Good point" },
  note: { sign: "i", name: "To know" },
  ask: { sign: "?", name: "To check" },
  out: { sign: "×", name: "Left out" },
};
// The questions come first, then the good points.
const ORDER: Level[] = ["out", "ask", "ok", "note"];

export function Findings({ findings }: { findings: Finding[] }) {
  const sorted = [...gathered(findings)].sort(
    (a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level),
  );
  return (
    <ul className="findings">
      {sorted.map((finding, index) => (
        <li key={index} className={`finding ${finding.level}`}>
          <span className="mark" aria-hidden="true">
            {MARKS[finding.level].sign}
          </span>
          <div>
            <span className="sr-only">{MARKS[finding.level].name}: </span>
            {sentence(finding)}
            {hasQuote(finding) && <Quote text={finding.quote} />}
          </div>
        </li>
      ))}
    </ul>
  );
}

/** The words of the buyer, in French, never mixed with the ones of the page. */
function Quote({ text }: { text: string }) {
  return (
    <q className="quote" lang="fr">
      {text}
    </q>
  );
}

/** Every lot of the contract, so that the one of the trade is seen among them. */
function Lots({ notice }: { notice: Notice }) {
  const mine = notice.lots.filter((lot) => lot.mine).length;
  return (
    <details className="lots">
      <summary>
        <span className="strip" aria-hidden="true">
          {notice.lots.slice(0, 24).map((lot, index) => (
            <i key={index} className={lot.mine ? "mine" : ""} />
          ))}
        </span>
        {mine} of {notice.lots.length} lots
      </summary>
      <ul>
        {notice.lots.map((lot, index) => (
          <li key={index} className={lot.mine ? "mine" : ""}>
            <b>{lot.number}</b> <span lang="fr">{lot.title}</span>
            {lot.amount !== null && <span className="amount"> {euros(lot.amount)}</span>}
            {lot.mine && <span className="sr-only"> (your trade)</span>}
          </li>
        ))}
      </ul>
    </details>
  );
}

export interface CardProps {
  notice: Notice;
  /** Nothing can be decided without a private link. */
  choice?: Choice;
  onChoose?: (notice: Notice, choice: Choice) => void;
  invented?: boolean;
}

export function Card({ notice, choice = "", onChoose, invented = false }: CardProps) {
  const mine = notice.lots.filter((lot) => lot.mine);
  // The lot that the sorting talks about first.
  const told = notice.findings.find((finding) => finding.code.startsWith("trade"))?.values.lot;
  const first = mine.find((lot) => lot.number === told) ?? mine[0];
  const id = `avis-${notice.id}`;
  return (
    <article className={`card ${notice.group} ${choice}`} aria-labelledby={id}>
      <div className="date">
        <span className="left">
          <strong>{notice.days}</strong> {notice.days === 1 ? "day" : "days"}
        </span>
        <span>
          {dayOf(notice.deadline)}
          <br />
          at {hourOf(notice.deadline)}
        </span>
      </div>
      <div className="body">
        <header>
          <h3 id={id}>
            {first ? (
              <>
                <span className="number">Lot {first.number}</span>{" "}
                <span lang="fr">{first.title}</span>
                {mine.length > 1 && (
                  <span className="more"> and {count(mine.length - 1, "other", "others")}</span>
                )}
              </>
            ) : (
              <span lang="fr">{notice.title}</span>
            )}
          </h3>
          {notice.new && <span className="tag new">New</span>}
          {choice === "go" && <span className="tag go">You go for it</span>}
        </header>
        <p className="from">
          {first && (
            <span className="project" lang="fr">
              {notice.title}
            </span>
          )}
          <span>
            <span lang="fr">{notice.buyer}</span>
            {notice.kilometres !== null && <> · {notice.kilometres} km</>}
          </span>
        </p>
        {notice.lots.length > 0 && <Lots notice={notice} />}
        <Findings findings={notice.findings} />
        {notice.tasks.length > 0 && (
          <details className="tasks">
            <summary>What to prepare</summary>
            <ol>
              {notice.tasks.map((task) => (
                <li key={task.code}>
                  {taskOf(task)}
                  {TERMS[task.code] && (
                    <>
                      {" "}
                      (<span lang="fr">{TERMS[task.code]}</span>)
                    </>
                  )}
                  {task.quote && <Quote text={task.quote} />}
                </li>
              ))}
            </ol>
            <p className="fine">
              The quotes come from the notice, in French. The rest is what is usually asked: only
              the rules of the consultation count.
            </p>
          </details>
        )}
        <div className="actions">
          {onChoose && (
            <>
              <button
                type="button"
                aria-pressed={choice === "go"}
                onClick={() => onChoose(notice, choice === "go" ? "" : "go")}
              >
                I go for it
              </button>
              <button
                type="button"
                className="quiet"
                aria-pressed={choice === "no"}
                onClick={() => onChoose(notice, choice === "no" ? "" : "no")}
              >
                Not for me
              </button>
            </>
          )}
          <button type="button" className="quiet" onClick={() => download(notice)}>
            Date for my calendar
          </button>
          {invented ? (
            <span className="fine">Invented notice</span>
          ) : (
            <a href={officialOf(notice)} target="_blank" rel="noreferrer">
              Official notice {notice.id}
            </a>
          )}
          {!invented && notice.documents && (
            <a href={notice.documents} target="_blank" rel="noreferrer">
              File of the buyer
            </a>
          )}
        </div>
      </div>
    </article>
  );
}
