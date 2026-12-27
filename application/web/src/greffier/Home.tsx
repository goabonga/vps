// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Event, Kind, Summary } from "./api";
import { Movements, Waiting } from "./parts";
import { Paste } from "./Paste";
import { day, t } from "./texts";
import { useAnswer, useRegister } from "./useAnswer";

// As many as the api gives at once: they are put together.
const COUNT = 100;

function LastMovements({ since }: { since: string }) {
  const register = useRegister();
  const [kind, setKind] = useState<Kind | "">("exact");
  const { data, error, retry } = useAnswer<Event[]>("/movements", { kind, count: COUNT });
  const choices: [Kind | "", string][] = [
    ["exact", t.kinds.exact],
    ["floating", t.kinds.floating],
    ["", t.all],
  ];
  return (
    <section aria-labelledby="movements">
      <div className="heading">
        <h2 id="movements">{t.movements}</h2>
        <a href={register.address("/feed.atom", { kind })}>{t.feed}</a>
      </div>
      <fieldset className="choices">
        <legend>{t.show}</legend>
        {choices.map(([value, label]) => (
          <label key={value}>
            <input
              type="radio"
              name="kind"
              checked={kind === value}
              onChange={() => setKind(value)}
            />
            {label}
          </label>
        ))}
      </fieldset>
      {!data ? (
        <Waiting error={error} retry={retry} />
      ) : data.length ? (
        <Movements events={data} />
      ) : (
        <p className="blank">
          {kind === "exact" ? t.none.exact(day(since)) : t.none.other(day(since))}
        </p>
      )}
      <p className="quiet">{t.notJudged}</p>
    </section>
  );
}

export function Home({ summary }: { summary: Summary | undefined }) {
  return (
    <>
      <h1 tabIndex={-1}>{t.title}</h1>
      <p className="lead">{summary?.actions ? t.intro(summary.actions) : t.introEmpty}</p>
      <Paste />
      {summary?.first_round_at && <LastMovements since={summary.first_round_at} />}
    </>
  );
}
