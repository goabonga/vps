// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useRef, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import { Client } from "./client";
import type { AppConfig } from "./config";
import { Home } from "./Home";
import { ProductPage } from "./ProductPage";
import { ReportPage } from "./ReportPage";
import { link, parse, type Route } from "./route";
import { SendPage } from "./SendPage";
import { SourcesPage } from "./SourcesPage";
import { SpacePage } from "./SpacePage";
import { t } from "./texts";
import { VersionPage } from "./VersionPage";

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
  return (
    <span>
      api{" "}
      <span data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</span>{" "}
      <span data-testid="api-health">
        {api === undefined ? "…" : api?.healthy ? "healthy" : "unavailable"}
      </span>
      , web <span data-testid="web-version">{__APP_VERSION__}</span>, ssr{" "}
      <span data-testid="ssr-version">{config.ssrVersion || "dev"}</span>
    </span>
  );
}

export function App({ config }: { config: AppConfig }) {
  const [fresh, setFresh] = useState("");
  const route = useRoute();
  const key = "key" in route ? route.key : "";
  const client = useMemo(() => new Client(config.apiUrl, key), [config.apiUrl, key]);
  const main = useRef<HTMLElement>(null);
  const moved = useRef(false);

  useEffect(() => {
    document.title = `Sillage: ${t.tagline}`;
  }, []);

  // Another screen: who reads with a keyboard or a voice starts at its beginning.
  useEffect(() => {
    if (moved.current) {
      window.scrollTo(0, 0);
      main.current?.focus();
    }
    moved.current = true;
  }, [route]);

  let screen;
  switch (route.screen) {
    case "home":
      screen = <Home apiUrl={config.apiUrl} opened={setFresh} />;
      break;
    case "sources":
      screen = <SourcesPage />;
      break;
    case "space":
      screen = (
        <SpacePage
          key={key}
          client={client}
          fresh={fresh === key}
          kept={() => setFresh("")}
          renewed={(renewed) => {
            setFresh(renewed);
            window.location.replace(link(renewed));
          }}
        />
      );
      break;
    case "send":
      screen = <SendPage client={client} product={route.product} />;
      break;
    case "product":
      screen = <ProductPage client={client} id={route.product} apiUrl={config.apiUrl} />;
      break;
    case "version":
      screen = <VersionPage key={route.version} client={client} id={route.version} />;
      break;
    case "report":
      screen = <ReportPage client={client} id={route.version} />;
      break;
  }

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
        {t.skip}
      </a>
      <header className="top screen-only">
        <a className="brand" href={key ? link(key) : "#/"}>
          <svg viewBox="0 0 28 20" aria-hidden="true">
            <path d="M2 10 26 2M2 10l24 8M2 10h24" />
            <circle cx="3" cy="10" r="3" />
          </svg>
          Sillage
        </a>
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        {screen}
      </main>
      <footer className="bottom screen-only">
        <a href="#/sources">{t.sourcesLink}</a>
        <Running config={config} />
      </footer>
    </>
  );
}
