// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback } from "react";

import type { Client } from "./client";
import { EntryPage } from "./EntryPage";
import { ExpensePage, YearPage } from "./ExpensePage";
import { ExpensesPage } from "./ExpensesPage";
import { HandoverPage } from "./HandoverPage";
import { address, link, type Route, type Screen } from "./route";
import { SharesPage } from "./SharesPage";
import { TimelinePage } from "./TimelinePage";
import { TodayPage } from "./TodayPage";
import { CopyLink, Loaded, Problem } from "./ui";
import { useData } from "./useData";

const TABS: [Screen, string, Screen[]][] = [
  ["today", "Today", []],
  ["timeline", "Timeline", ["entry"]],
  ["expenses", "Expenses", ["expense", "year"]],
  ["shares", "Lots", []],
  ["handover", "Handover", []],
];

export function BuildingPage({
  client,
  route,
  fresh,
  kept,
  renewed,
}: {
  client: Client;
  route: Exclude<Route, { screen: "home" }>;
  /** Whether the link was just made: it is time to say that it must be kept. */
  fresh: boolean;
  kept: () => void;
  renewed: (secret: string) => void;
}) {
  const { screen, secret, id } = route;
  const read = useCallback(async () => {
    const [building, shares, log, expenses] = await Promise.all([
      client.building(),
      client.shares(),
      client.log(),
      client.expenses(),
    ]);
    return { building, shares, log, expenses };
  }, [client]);
  const data = useData(read);

  return (
    <Loaded data={data}>
      {({ building, shares, log, expenses }) => {
        const { editor } = building;
        const about = { client, secret, editor, changed: data.reload };
        const entry = log.entries.find((one) => one.id === id);
        return (
          <>
            <header className="building">
              <p className="plate">{building.name}</p>
              <nav aria-label="The building" className="screen-only">
                {TABS.map(([tab, label, inside]) => (
                  <a
                    key={tab}
                    href={link(secret, tab)}
                    aria-current={
                      tab === screen ? "page" : inside.includes(screen) ? "true" : undefined
                    }
                  >
                    {label}
                  </a>
                ))}
              </nav>
              <h1 className="hidden">{building.name}</h1>
            </header>
            {fresh && (
              <div className="keep screen-only" role="status">
                <CopyLink
                  label="Keep this link: it is the only key, and nobody can find it again."
                  value={address(secret)}
                />
                <button type="button" onClick={kept}>
                  It is kept
                </button>
              </div>
            )}
            {!editor && (
              <p className="hint">You are reading this log. This link changes nothing.</p>
            )}
            {screen === "today" && <TodayPage {...about} log={log} />}
            {screen === "timeline" && <TimelinePage {...about} log={log} />}
            {screen === "entry" &&
              (id && !entry ? (
                <Problem code="not_found" />
              ) : (
                <EntryPage key={id} {...about} entry={entry} />
              ))}
            {screen === "expenses" && (
              <ExpensesPage {...about} shares={shares} expenses={expenses} />
            )}
            {screen === "expense" && <ExpensePage key={id} {...about} id={id} />}
            {screen === "year" && <YearPage key={id} {...about} year={Number(id)} />}
            {screen === "shares" && <SharesPage {...about} shares={shares} />}
            {screen === "handover" && (
              <HandoverPage {...about} building={building} renewed={renewed} />
            )}
          </>
        );
      }}
    </Loaded>
  );
}
