// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useRef, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import { BuildingPage } from "./BuildingPage";
import { Client } from "./client";
import type { AppConfig } from "./config";
import { Home } from "./Home";
import { link, parse, type Route } from "./route";

function useRoute(): Route {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const changed = () => setHash(window.location.hash);
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  return useMemo(() => parse(hash), [hash]);
}

/** The state and the versions of the services, for who operates them. */
function Running({ config }: { config: AppConfig }) {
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
    <small>
      api{" "}
      <span data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</span>{" "}
      <span data-testid="api-health">{health}</span>, web{" "}
      <span data-testid="web-version">{__APP_VERSION__}</span>, ssr{" "}
      <span data-testid="ssr-version">{config.ssrVersion || "development"}</span>
    </small>
  );
}

export function App({ config }: { config: AppConfig }) {
  // The secret that was just made, until its owner says that it is kept.
  const [fresh, setFresh] = useState("");
  const route = useRoute();
  const secret = route.screen === "home" ? "" : route.secret;
  const client = useMemo(() => new Client(config.apiUrl, secret), [config.apiUrl, secret]);
  const main = useRef<HTMLElement>(null);
  const moved = useRef(false);

  // Another screen: who reads with a keyboard or a voice starts at its beginning.
  useEffect(() => {
    if (moved.current) {
      window.scrollTo(0, 0);
      main.current?.focus();
    }
    moved.current = true;
  }, [route]);

  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(event) => {
          // The address after the # is the one of the screen.
          event.preventDefault();
          main.current?.focus();
        }}
      >
        Go to the content
      </a>
      <header className="top screen-only">
        <a className="brand" href={secret ? link(secret) : "#/"}>
          <svg viewBox="0 0 32 24" aria-hidden="true">
            <path d="M2 22V14L28 2h2v8M9 19v-8M16 16V8M23 13V5" />
          </svg>
          Main courante
        </a>
        {secret && <a href="#/">Close the building</a>}
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        {route.screen === "home" ? (
          <Home client={client} opened={setFresh} />
        ) : (
          <BuildingPage
            key={secret}
            client={client}
            route={route}
            fresh={fresh === secret}
            kept={() => setFresh("")}
            renewed={(renewed) => {
              setFresh(renewed);
              window.location.replace(link(renewed));
            }}
          />
        )}
      </main>
      <footer className="screen-only">
        <span>Dates and cents, not legal advice.</span> <Running config={config} />
      </footer>
    </>
  );
}
