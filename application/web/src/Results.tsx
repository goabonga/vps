// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useState } from "react";

import { Card, Findings } from "./Card";
import { officialOf } from "./calendar";
import type { Answer, Choice, Notice, Profile, Reading } from "./client";
import { Sieve } from "./Sieve";
import { count, dayOf, hourOf, REASONS } from "./words";

const SHOWN = 5;
const TWO_DAYS = 48 * 3600_000;

export interface ResultsProps {
  answer: Answer;
  profile: Profile;
  /** Missing for the example, which reads nothing. */
  reading?: Reading;
  choices?: Record<string, Choice>;
  onChoose?: (notice: Notice, choice: Choice) => void;
  /** Sorts again with a profile that lets a notice in. */
  onChange?: (profile: Profile) => void;
}

/** How old the notices are, and what that means. */
function Freshness({ reading }: { reading: Reading }) {
  const [now] = useState(() => Date.now());
  if (!reading.done_at) {
    return (
      <p className="notice-bar" role="status">
        This server has not read any notice yet: the list is empty, and says nothing about the open
        contracts. <a href="#example">See the example</a>
      </p>
    );
  }
  const old = now - new Date(reading.done_at).getTime() > TWO_DAYS;
  return (
    <p className={old ? "notice-bar" : "fine"} role={old ? "status" : undefined}>
      Notices read on {dayOf(reading.done_at)} at {hourOf(reading.done_at)}, in the BOAMP, the
      official bulletin of French public contracts.
      {old && " This is old: some are surely missing."}
      {reading.failing && " The last reading failed."}
    </p>
  );
}

/** The one change that would let a notice in, when there is one. */
function fix(notice: Notice, profile: Profile): { label: string; profile: Profile } | null {
  if (notice.reason.startsWith("place") && notice.kilometres) {
    const radius = Math.min(200, Math.ceil(notice.kilometres / 5) * 5);
    return { label: `Go up to ${radius} km`, profile: { ...profile, radius } };
  }
  const word = notice.findings.find((finding) => finding.code === "refused")?.values.word;
  if (word) {
    const refused = profile.refused.filter((one) => one !== word);
    return { label: `Accept “${word}”`, profile: { ...profile, refused } };
  }
  return null;
}

function Near({
  notice,
  profile,
  invented,
  onChange,
}: {
  notice: Notice;
  profile: Profile;
  invented: boolean;
  onChange?: (profile: Profile) => void;
}) {
  const change = onChange && fix(notice, profile);
  const mine = notice.lots.find((lot) => lot.mine);
  return (
    <li className="near">
      <div>
        <h3 lang="fr">{mine ? `Lot ${mine.number} · ${mine.title}` : notice.title}</h3>
        <p className="from">
          {mine && (
            <span className="project" lang="fr">
              {notice.title}
            </span>
          )}
          <span lang="fr">{notice.buyer}</span>
        </p>
        <Findings findings={notice.findings.filter((finding) => finding.level === "out")} />
      </div>
      <div className="actions">
        {change && (
          <button type="button" className="quiet" onClick={() => onChange(change.profile)}>
            {change.label}
          </button>
        )}
        {!invented && (
          <a href={officialOf(notice)} target="_blank" rel="noreferrer">
            Official notice {notice.id}
          </a>
        )}
      </div>
    </li>
  );
}

/** The first ones: nobody has more evenings than that. */
function Few({ notices, card }: { notices: Notice[]; card: (notice: Notice) => ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <>
      {(all ? notices : notices.slice(0, SHOWN)).map(card)}
      {!all && notices.length > SHOWN && (
        <button type="button" className="quiet more-button" onClick={() => setAll(true)}>
          Show {count(notices.length - SHOWN, "more notice", "more notices")}
        </button>
      )}
    </>
  );
}

export function Results({
  answer,
  profile,
  reading,
  choices = {},
  onChoose,
  onChange,
}: ResultsProps) {
  const invented = !reading;
  const refused = (notice: Notice) => choices[notice.id] === "no";
  const evening = answer.evening.filter((notice) => !refused(notice));
  const ask = answer.ask.filter((notice) => !refused(notice));
  const set = [...answer.evening, ...answer.ask].filter(refused);
  const card = (notice: Notice) => (
    <Card
      key={notice.id}
      notice={notice}
      choice={choices[notice.id]}
      onChoose={onChoose}
      invented={invented}
    />
  );
  const left = Object.entries(answer.reasons);

  return (
    <>
      {reading && <Freshness reading={reading} />}
      <Sieve stages={answer.stages} />

      <section aria-labelledby="evening">
        <h2 id="evening">Worth an evening</h2>
        <p className="lead">
          Nothing in the notice stands against it. The nearest date comes first, and there is no
          other ranking.
        </p>
        {evening.length === 0 && (
          <p className="empty">
            No notice today. This is an answer: keep your evening
            {ask.length > 0 && ", or ask one of the questions below"}.
          </p>
        )}
        <Few notices={evening} card={card} />
      </section>

      {ask.length > 0 && (
        <section aria-labelledby="ask">
          <h2 id="ask">A question first</h2>
          <p className="lead">
            A phone call or a line of the rules will settle it. Do not spend the evening on it
            before that.
          </p>
          <Few notices={ask} card={card} />
        </section>
      )}

      {answer.near.length > 0 && (
        <section aria-labelledby="near">
          <h2 id="near">Left out for one reason only</h2>
          <p className="lead">If this reason is not one for you, change it.</p>
          <ul className="near-list">
            {answer.near.map((notice) => (
              <Near
                key={notice.id}
                notice={notice}
                profile={profile}
                invented={invented}
                onChange={onChange}
              />
            ))}
          </ul>
        </section>
      )}

      {left.length > 0 && (
        <section aria-labelledby="out">
          <h2 id="out">The rest: within your reach, but left out</h2>
          <ul className="reasons">
            {left.map(([reason, number]) => (
              <li key={reason}>
                <strong>{number}</strong> {REASONS[reason] ?? reason}
              </li>
            ))}
          </ul>
          {answer.others.length > 0 && (
            <details className="others">
              <summary>
                Check {count(answer.others.length, "notice left out", "notices left out")}
              </summary>
              <ul>
                {answer.others.map((notice) => (
                  <li key={notice.id}>
                    <b lang="fr">{notice.title}</b>
                    <span lang="fr">{notice.buyer}</span>
                    <Findings
                      findings={notice.findings.filter((finding) => finding.level === "out")}
                    />
                    {!invented && (
                      <a href={officialOf(notice)} target="_blank" rel="noreferrer">
                        Official notice {notice.id}
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      {set.length > 0 && (
        <section aria-labelledby="set-aside">
          <h2 id="set-aside">Not for you</h2>
          <ul className="others-set">
            {set.map((notice) => (
              <li key={notice.id}>
                <span lang="fr">{notice.title}</span>{" "}
                <button type="button" className="quiet" onClick={() => onChoose?.(notice, "")}>
                  Take back
                  <span className="sr-only" lang="fr">
                    {" "}
                    {notice.title}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
