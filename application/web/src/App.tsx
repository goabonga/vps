// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import { Client } from "./client";
import type { AppConfig } from "./config";
import { Home } from "./Home";
import { PlanPage } from "./PlanPage";
import { parse, type Route } from "./route";
import { SourcesPage } from "./SourcesPage";

function useRoute(): Route {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const follow = () => {
      // "#start" is a place in the page, not a screen.
      if (/^#?(\/|$)/.test(location.hash)) {
        setHash(location.hash);
      }
    };
    addEventListener("hashchange", follow);
    return () => removeEventListener("hashchange", follow);
  }, []);
  return useMemo(() => parse(hash), [hash]);
}

/** The state of the service, that the tests of a deployed page read. */
function Status({ config }: { config: AppConfig }) {
  // undefined while the api has not answered, null when it cannot be reached.
  const [api, setApi] = useState<ApiState | null>();

  useEffect(() => {
    const controller = new AbortController();
    fetchApiState(config.apiUrl, controller.signal)
      .then(setApi)
      .catch(() => {
        if (!controller.signal.aborted) {
          setApi(null);
        }
      });
    return () => controller.abort();
  }, [config.apiUrl]);

  const health = api === undefined ? "…" : api?.healthy ? "healthy" : "unavailable";

  return (
    <dl className="status">
      <dt>api</dt>
      <dd data-testid="api-health">{health}</dd>
      <dt>api version</dt>
      <dd data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</dd>
      <dt>web version</dt>
      <dd data-testid="web-version">{__APP_VERSION__}</dd>
      <dt>ssr version</dt>
      <dd data-testid="ssr-version">{config.ssrVersion || "development"}</dd>
    </dl>
  );
}

export function App({ config }: { config: AppConfig }) {
  const route = useRoute();
  const client = useMemo(() => new Client(config.apiUrl), [config.apiUrl]);
  // Another screen starts from its top.
  const screen = route.screen === "plan" ? route.tab : route.screen;
  useEffect(() => {
    // Nothing is returned: some browsers give a promise, that React would take for a cleanup.
    scrollTo({ top: 0, behavior: "instant" });
  }, [screen]);

  return (
    <>
      <header className="site">
        <a href="#/" className="brand">
          Rebours
        </a>
        <span>the crop plan that starts from the baskets</span>
      </header>
      <main>
        {route.screen === "home" && <Home client={client} gone={false} />}
        {route.screen === "sources" && <SourcesPage />}
        {route.screen === "plan" && (
          <PlanPage key={route.key} apiUrl={config.apiUrl} planKey={route.key} tab={route.tab} />
        )}
      </main>
      <footer className="site">
        <p>
          Assumptions to correct, never promises. <a href="#/sources">The sources</a>
        </p>
        <Status config={config} />
      </footer>
    </>
  );
}
