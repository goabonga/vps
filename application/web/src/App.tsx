// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import type { AppConfig } from "./config";
import { Home } from "./Home";
import { LogPage, SamplePage } from "./LogPage";
import { useRoute } from "./route";

export function App({ config }: { config: AppConfig }) {
  const route = useRoute();
  return (
    <>
      <header className="top">
        <a href="#/">
          <span className="logo" aria-hidden="true" /> Recto Verso
        </a>
        <span>The faults of a French electronic invoice, explained</span>
      </header>
      <main>
        {route.page === "home" && <Home apiUrl={config.apiUrl} />}
        {route.page === "sample" && <SamplePage />}
        {route.page === "log" && (
          <LogPage key={route.key} apiUrl={config.apiUrl} secret={route.key} />
        )}
      </main>
      <Versions config={config} />
    </>
  );
}

/** The state of the services, that the tests of a deployment read. */
function Versions({ config }: { config: AppConfig }) {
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
        An independent tool, without any link with the French administration or an approved
        platform. The BR- rules are the ones of the European standard EN 16931, explained in our
        words.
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
