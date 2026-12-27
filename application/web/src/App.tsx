// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import type { AppConfig } from "./config";
import { EventPage } from "./EventPage";
import { Home } from "./Home";
import { MyPage } from "./MyPage";
import { readRoute } from "./route";

function useRoute() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const follow = () => setHash(location.hash);
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  return readRoute(hash);
}

export function App({ config }: { config: AppConfig }) {
  const route = useRoute();
  return (
    <>
      <header className="vest">
        <a href="#" lang="fr">
          Pied levé
        </a>
      </header>
      {route.page === "home" && <Home apiUrl={config.apiUrl} />}
      {route.page === "event" && (
        <EventPage key={route.secret} apiUrl={config.apiUrl} secret={route.secret} />
      )}
      {route.page === "mine" && (
        <MyPage key={route.secret} apiUrl={config.apiUrl} secret={route.secret} />
      )}
      <ServiceState config={config} />
    </>
  );
}

/** The state of the services, which the tests of the deployed page read. */
function ServiceState({ config }: { config: AppConfig }) {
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
    <footer className="service" lang="en">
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
