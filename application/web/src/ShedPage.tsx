// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { type Call, caller, Refusal, type Shed } from "./client";
import { LabelsPage } from "./LabelsPage";
import { LendPage } from "./LendPage";
import { LoanPage } from "./LoanPage";
import { link, type Route } from "./route";
import { StockPage } from "./StockPage";
import { TodayPage } from "./TodayPage";
import { Problem } from "./ui";
import { explain } from "./words";

export interface ScreenProps {
  shed: Shed;
  shedKey: string;
  names: Record<string, string>;
  call: Call;
  /** Reads the shed again, after a change. */
  reload: () => Promise<void>;
}

const TABS = [
  ["today", "Today"],
  ["lend", "Lend"],
  ["stock", "Equipment"],
] as const;

/** How often the counter looks at what the others did. */
const REFRESH = 20_000;

type ShedRoute = Exclude<Route, { screen: "home" | "crate" }>;

export function ShedPage({ apiUrl, route }: { apiUrl: string; route: ShedRoute }) {
  const [shed, setShed] = useState<Shed>();
  const [error, setError] = useState<Refusal>();
  const call = useMemo(() => caller(apiUrl, route.key), [apiUrl, route.key]);

  const reload = useCallback(async () => {
    try {
      setShed(await call<Shed>("GET", "/shed"));
      setError(undefined);
    } catch (refusal) {
      setError(refusal instanceof Refusal ? refusal : new Refusal("unavailable"));
    }
  }, [call]);

  useEffect(() => {
    const look = () => {
      if (!document.hidden) {
        void reload();
      }
    };
    // Not in the effect itself: the first render shows that it waits.
    const first = setTimeout(look, 0);
    const timer = setInterval(look, REFRESH);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [reload]);

  if (error?.code === "unknown_link" || (error && !shed)) {
    return (
      <main>
        <h1>The shed stays closed</h1>
        <Problem>{explain(error)}</Problem>
        <button className="second" onClick={() => void reload()}>
          Try again
        </button>{" "}
        <a href="#/">Back to the first page</a>
      </main>
    );
  }
  if (!shed) {
    return (
      <main>
        <p role="status">Opening the shed…</p>
      </main>
    );
  }

  const names = Object.fromEntries(shed.items.map((item) => [item.id, item.name]));
  const props: ScreenProps = { shed, shedKey: route.key, names, call, reload };
  const urgent = shed.shortages.length + shed.loans.filter((loan) => loan.state === "late").length;
  let screen: ReactNode;
  switch (route.screen) {
    case "lend":
      screen = <LendPage {...props} />;
      break;
    case "stock":
      screen = <StockPage {...props} />;
      break;
    case "labels":
      return <LabelsPage {...props} />;
    case "loan":
      screen = <LoanPage key={route.loan} {...props} id={route.loan} />;
      break;
    default:
      screen = <TodayPage {...props} />;
  }
  return (
    <div className="counter">
      <header className="top">
        <a className="stencil" href={link(route.key, "today")}>
          Remise
        </a>
        <p>{shed.name}</p>
      </header>
      <nav aria-label="Screens">
        {TABS.map(([name, text]) => (
          <a
            key={name}
            href={link(route.key, name)}
            aria-current={route.screen === name ? "page" : undefined}
          >
            {text}
            {name === "today" && urgent > 0 && (
              <span className="count">
                {urgent}
                <span className="unseen"> to settle</span>
              </span>
            )}
          </a>
        ))}
      </nav>
      <main>
        {error && <Problem>{`${explain(error)} You see the last known state.`}</Problem>}
        {screen}
      </main>
    </div>
  );
}
