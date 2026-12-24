// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import { createClient, type Site } from "./client";
import type { AppConfig } from "./config";
import { FaultPage } from "./FaultPage";
import { FindingPage } from "./FindingPage";
import { Home } from "./Home";
import { LinksPage } from "./LinksPage";
import { readView, type View } from "./route";
import { SendPage } from "./SendPage";
import { SitePage } from "./SitePage";
import { SummaryPage } from "./SummaryPage";
import { useData } from "./hooks";
import { Link, Waiting } from "./ui";

function useView(): View {
  const [view, setView] = useState(() => readView(window.location.hash));
  useEffect(() => {
    const change = () => {
      setView(readView(window.location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  return view;
}

type Inside = Exclude<View, { name: "home" }>;

function Opened({ view, config }: { view: Inside; config: AppConfig }) {
  const { secret } = view;
  const client = useMemo(() => createClient(config.apiUrl, secret), [config.apiUrl, secret]);
  const loaded = useData<Site>(client, "/site");
  return (
    <Waiting loaded={loaded}>
      {(site) => {
        const owner = site.role === "owner";
        const apiUrl = config.apiUrl || window.location.origin;
        const shared = { site, client, secret, owner, apiUrl, reload: loaded.reload };
        const menu: [Inside, string][] = [[{ name: "site", secret }, "Faults"]];
        if (owner) {
          menu.push([{ name: "send", secret }, "Send a report"]);
          menu.push([{ name: "finding", secret }, "Add a finding"]);
        }
        menu.push([{ name: "summary", secret }, "State of the work"]);
        if (owner) {
          menu.push([{ name: "links", secret }, "Links and deletion"]);
        }
        return (
          <>
            <nav className="tabs" aria-label={site.name}>
              <ul>
                {menu.map(([to, words]) => (
                  <li key={to.name}>
                    <Link to={to} current={view.name === to.name}>
                      {words}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            {view.name === "site" && <SitePage {...shared} />}
            {view.name === "fault" && (
              <FaultPage key={view.number} number={view.number} {...shared} />
            )}
            {view.name === "send" && <SendPage {...shared} />}
            {view.name === "finding" && <FindingPage {...shared} />}
            {view.name === "summary" && <SummaryPage site={site} />}
            {view.name === "links" && <LinksPage {...shared} />}
          </>
        );
      }}
    </Waiting>
  );
}

/** Read by the tests of the deployed page, and by who wonders why nothing answers. */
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
    <dl className="versions">
      <div>
        <dt>state</dt>
        <dd data-testid="api-health">{health}</dd>
      </div>
      <div>
        <dt>api</dt>
        <dd data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</dd>
      </div>
      <div>
        <dt>web</dt>
        <dd data-testid="web-version">{__APP_VERSION__}</dd>
      </div>
      <div>
        <dt>ssr</dt>
        <dd data-testid="ssr-version">{config.ssrVersion || "development"}</dd>
      </div>
    </dl>
  );
}

export function App({ config }: { config: AppConfig }) {
  const view = useView();
  return (
    <>
      {/* Not a link: the address after the # is the one of the view. */}
      <button
        type="button"
        className="skip"
        onClick={() => document.getElementById("content")?.focus()}
      >
        Skip to the content
      </button>
      <header className="top">
        <Link to={{ name: "home" }} className="brand">
          Reprise
        </Link>
      </header>
      <main id="content" tabIndex={-1}>
        {view.name === "home" ? (
          <Home config={config} />
        ) : (
          <Opened key={view.secret} view={view} config={config} />
        )}
      </main>
      <p id="announce" className="unseen" role="status" />
      <footer className="bottom">
        <p>
          The RGAA is the accessibility standard of the French State. Its criteria keep their number
          here; their descriptions are ours, in English, and are not the{" "}
          <a href="https://accessibilite.numerique.gouv.fr/methode/criteres-et-tests/">
            official text
          </a>
          . Reprise has no link with the French State.
        </p>
        <Versions config={config} />
      </footer>
    </>
  );
}
