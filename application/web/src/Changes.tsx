// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Change } from "./client";
import { link } from "./route";
import { day, t } from "./texts";
import { ExampleTag, LevelBadge, StatusTag } from "./ui";

const SHOWN = 8;
const PERIODS = [1, 7, 30];

export function Changes({
  changes,
  days,
  choose,
  spaceKey,
}: {
  changes: Change[];
  days: number;
  choose: (days: number) => void;
  spaceKey: string;
}) {
  const [all, setAll] = useState(false);
  const fresh = changes.filter((change) => change.kind === "new").length;
  const others = changes.length - fresh;
  const parts = [fresh && t.newCount(fresh), others && t.otherCount(others)].filter(Boolean);
  const shown = all ? changes : changes.slice(0, SHOWN);

  return (
    <section className="changes">
      <h1>
        {t.since(days)}: <em>{parts.length ? parts.join(", ") : t.nothingNew}</em>.
      </h1>
      <div className="choices" role="group" aria-label={t.period}>
        {PERIODS.map((period) => (
          <button
            type="button"
            key={period}
            aria-pressed={period === days}
            onClick={() => choose(period)}
          >
            {t.days(period)}
          </button>
        ))}
      </div>
      {shown.length > 0 && (
        <ol className="log">
          {shown.map((change) => (
            <li key={`${change.kind}-${change.product.id}-${change.key}`}>
              <time dateTime={change.at}>{day(change.at)}</time>
              <div>
                <p className="log-title">
                  <strong>{t.kind[change.kind]}</strong>{" "}
                  <LevelBadge level={change.severity.level} />{" "}
                  {change.kind === "severity" && change.previous && (
                    <span className="muted">
                      ({t.from} {t.level[change.previous]}){" "}
                    </span>
                  )}
                  <span className="mono">{change.key}</span>
                </p>
                {change.summary && <p>{change.summary}</p>}
                <p className="muted">
                  {change.components.map((part) => `${part.package} ${part.version}`).join(", ")}
                </p>
                <ul className="touched">
                  {change.versions.map((version) => (
                    <li key={version.id}>
                      <a href={link(spaceKey, "version", version.id)}>
                        {change.product.name} <span className="mono">{version.name}</span>
                      </a>{" "}
                      {version.customers !== null && (
                        <span className="muted">({t.customers(version.customers)})</span>
                      )}{" "}
                      <StatusTag status={version.status} />
                    </li>
                  ))}
                </ul>
                {change.product.demo && <ExampleTag />}
              </div>
            </li>
          ))}
        </ol>
      )}
      {changes.length > shown.length && (
        <button type="button" onClick={() => setAll(true)}>
          {t.showAll} ({changes.length})
        </button>
      )}
    </section>
  );
}
