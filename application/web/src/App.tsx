// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import { ApiPage } from "./ApiPage";
import { Client } from "./client";
import type { AppConfig } from "./config";
import { Home } from "./Home";
import { useRoute } from "./route";
import { SpacePage } from "./SpacePage";

export function App({ config }: { config: AppConfig }) {
  const route = useRoute();
  const client = useMemo(() => new Client(config.apiUrl, route.link), [config.apiUrl, route.link]);
  return (
    <>
      <header>
        <a href="#" className="brand">
          <svg viewBox="0 0 28 28" aria-hidden="true">
            <path d="M6 2v24M14 2v7q0 3 -3 4M14 26v-7q0 -3 3 -4M22 2v24" />
          </svg>
          Accroc
        </a>
      </header>
      <main key={`${route.link} ${route.api}`}>
        {route.link && route.api ? (
          <ApiPage client={client} route={route} apiUrl={config.apiUrl} />
        ) : route.link ? (
          <SpacePage client={client} link={route.link} />
        ) : (
          <Home client={client} />
        )}
      </main>
      <State config={config} />
    </>
  );
}

/** What runs, for who operates it: the tests of the deployed page read it. */
function State({ config }: { config: AppConfig }) {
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
    <footer>
      <p>
        Accroc keeps the descriptions without their examples, and what you say you use. It never
        receives your recordings. A proposal on trial, with no guarantee of service.
      </p>
      <dl>
        <dt>api</dt>
        <dd data-testid="api-health">{health}</dd>
        <dt>api version</dt>
        <dd data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</dd>
        <dt>web version</dt>
        <dd data-testid="web-version">{__APP_VERSION__}</dd>
        <dt>ssr version</dt>
        <dd data-testid="ssr-version">{config.ssrVersion || "development"}</dd>
      </dl>
    </footer>
  );
}
