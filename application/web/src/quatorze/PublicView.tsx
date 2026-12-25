// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { FAMILIES, nameOf } from "./allergens";
import { ApiError, openApi } from "./client";
import { type Group, groupOf } from "./filter";
import { bySection } from "./sections";
import { formatDate, t } from "./texts";
import type { PublicDish, PublicSheet } from "./types";
import { Allergens, Mark, Waiting } from "./ui";

/** The page behind the QR code. It never says that a dish is safe: it says what the kitchen
 * declared, and sends people to the staff. */
export function PublicView({ apiUrl, code }: { apiUrl: string; code: string }) {
  const [sheet, setSheet] = useState<PublicSheet>();
  const [error, setError] = useState<unknown>();
  const [again, setAgain] = useState(0);

  // Again when the page comes back on the screen: it may have stayed open since yesterday.
  useEffect(() => {
    const controller = new AbortController();
    const load = () => {
      if (document.visibilityState !== "visible") return;
      openApi(apiUrl)
        .sheet(code, controller.signal)
        .then((answer) => {
          setSheet(answer);
          setError(undefined);
        })
        .catch((problem: unknown) => {
          if (controller.signal.aborted) return;
          // What was on the screen may be wrong now.
          setSheet(undefined);
          setError(problem);
        });
    };
    load();
    document.addEventListener("visibilitychange", load);
    return () => {
      controller.abort();
      document.removeEventListener("visibilitychange", load);
    };
  }, [apiUrl, code, again]);

  const missing = error instanceof ApiError && error.code === "unknown_sheet";
  return (
    <div className="public">
      <header className="cloth">
        <Mark />
      </header>
      {sheet?.example && <aside className="example">{t.example}</aside>}
      <main>
        {sheet ? (
          <Dishes sheet={sheet} />
        ) : error === undefined ? (
          <Waiting />
        ) : (
          <div role="alert">
            <h1>{missing ? t.publicMissing : t.publicFailed}</h1>
            <p>{missing ? t.publicMissingHelp : t.publicFailedHelp}</p>
            {!missing && (
              <button type="button" className="strong" onClick={() => setAgain(again + 1)}>
                {t.retry}
              </button>
            )}
          </div>
        )}
      </main>
      <footer>{t.declared}</footer>
    </div>
  );
}

function Dishes({ sheet }: { sheet: PublicSheet }) {
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const toggle = (code: string) => {
    const next = new Set(chosen);
    if (!next.delete(code)) next.add(code);
    setChosen(next);
  };
  const groups: Record<Group, PublicDish[]> = { contains: [], checking: [], traces: [], none: [] };
  for (const dish of sheet.dishes) groups[groupOf(dish, chosen)].push(dish);
  const titles: [Group, string][] = [
    ["contains", t.groupContains],
    ["checking", t.groupChecking],
    ["traces", t.groupTraces],
    ["none", t.groupNone],
  ];

  return (
    <>
      <p className="name">{sheet.kitchen}</p>
      <h1>{t.publicTitle(sheet.menu)}</h1>
      {sheet.event_date && <p>{t.forEvent(formatDate(sheet.event_date))}</p>}
      <p className="soft">{t.updated(formatDate(sheet.published_at), sheet.number)}</p>
      <p className="notice">{t.publicNotice}</p>
      <fieldset className="filter">
        <legend>{t.choose}</legend>
        <div className="tiles">
          {FAMILIES.map(({ code }) => (
            <label key={code}>
              <input type="checkbox" checked={chosen.has(code)} onChange={() => toggle(code)} />
              <span>{nameOf(code)}</span>
            </label>
          ))}
        </div>
        {chosen.size > 0 && (
          <button type="button" className="quiet" onClick={() => setChosen(new Set())}>
            {t.clear}
          </button>
        )}
      </fieldset>
      <p className="counts" role="status">
        {chosen.size > 0 &&
          t.counts(
            groups.contains.length,
            groups.checking.length + groups.traces.length,
            groups.none.length,
          )}
      </p>
      {chosen.size > 0
        ? titles
            .filter(([group]) => groups[group].length > 0)
            .map(([group, title]) => (
              <section key={group} className={`group ${group}`}>
                <h2>{title}</h2>
                {group === "none" && <p>{t.groupNoneHelp}</p>}
                <DishList dishes={groups[group]} />
              </section>
            ))
        : bySection(sheet.dishes).map(([section, dishes]) => (
            <section key={section}>
              <h2>{section || t.noSection}</h2>
              <DishList dishes={dishes} />
            </section>
          ))}
    </>
  );
}

function DishList({ dishes }: { dishes: PublicDish[] }) {
  return (
    <ul className="tickets">
      {dishes.map((dish, index) => (
        <li key={index} className={dish.checking ? "checking" : ""}>
          <h3>{dish.name}</h3>
          {dish.checking && <p className="warning">{t.checking}</p>}
          <Allergens contains={dish.contains} traces={dish.traces} />
        </li>
      ))}
    </ul>
  );
}
