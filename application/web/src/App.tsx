// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useRef, useState } from "react";

import { fetchApiState } from "./api";
import type { AppConfig } from "./config";
import { ActionPage } from "./greffier/ActionPage";
import { Actions } from "./greffier/Actions";
import { Register, type Summary } from "./greffier/api";
import { Home } from "./greffier/Home";
import { RegisterPage } from "./greffier/RegisterPage";
import { parseRoute } from "./greffier/route";
import { moment, t } from "./greffier/texts";
import { RegisterContext, useAnswer } from "./greffier/useAnswer";

const LATE = 2 * 60 * 60 * 1000;

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const change = () => setHash(window.location.hash);
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  return hash;
}

/** Whether the api answers and its version, unknown when it does not. */
function useApi(apiUrl: string): { version: string; healthy?: boolean } {
  const [api, setApi] = useState<{ version: string; healthy?: boolean }>({ version: "…" });
  useEffect(() => {
    const controller = new AbortController();
    fetchApiState(apiUrl, controller.signal)
      .then(setApi)
      .catch(() => {
        if (!controller.signal.aborted) {
          setApi({ version: "unknown", healthy: false });
        }
      });
    return () => controller.abort();
  }, [apiUrl]);
  return api;
}

/** What to know before believing the page. */
function Warning({ summary, now }: { summary: Summary; now: number }) {
  const last = summary.last_round;
  const texts = [
    summary.log?.name.endsWith("/demonstration") && t.demonstration,
    summary.log?.temporary && t.temporary,
    !last && t.empty,
    last && now - Date.parse(last.ended) > LATE && t.late(moment(last.ended)),
  ].filter((text) => typeof text === "string");
  return texts.map((text) => (
    <p key={text} className="notice">
      {text}
    </p>
  ));
}

function Screens({ config }: { config: AppConfig }) {
  const hash = useHash();
  const route = parseRoute(hash);
  const { data: summary } = useAnswer<Summary>("");
  const api = useApi(config.apiUrl);
  // The tests of the cluster read these words.
  const health = api.healthy === undefined ? "…" : api.healthy ? "healthy" : "unavailable";
  const main = useRef<HTMLElement>(null);
  const shown = useRef(hash);
  const [now] = useState(() => Date.now());

  const titles = {
    home: t.title,
    actions: t.actionsTitle,
    action: route.name === "action" ? route.action : "",
    register: t.registerTitle,
    lost: t.lost,
  };
  const title = titles[route.name];
  useEffect(() => {
    document.title = `${title} · Greffier`;
  }, [title]);
  useEffect(() => {
    // A new screen starts at its title, for the keyboard and the screen readers too.
    if (shown.current !== hash) {
      shown.current = hash;
      main.current?.querySelector("h1")?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }, [hash]);

  const pages = [
    ["#/", t.home, route.name === "home"],
    ["#/actions", t.actions, route.name === "actions" || route.name === "action"],
    ["#/register", t.register, route.name === "register"],
  ] as const;

  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(event) => {
          // The # is already the address of the screen.
          event.preventDefault();
          main.current?.focus();
        }}
      >
        {t.skip}
      </a>
      <header>
        <a className="brand" href="#/">
          Greffier
        </a>
        <nav aria-label={t.menu}>
          {pages.map(([href, label, current]) => (
            <a key={href} href={href} aria-current={current ? "page" : undefined}>
              {label}
            </a>
          ))}
        </nav>
      </header>
      <main ref={main} id="main" tabIndex={-1}>
        {summary && <Warning summary={summary} now={now} />}
        {route.name === "home" && <Home summary={summary} />}
        {route.name === "actions" && <Actions />}
        {route.name === "action" && <ActionPage key={hash} name={route.action} tag={route.tag} />}
        {route.name === "register" && <RegisterPage summary={summary} />}
        {route.name === "lost" && (
          <>
            <h1 tabIndex={-1}>{t.lost}</h1>
            <p>
              <a href="#/">{t.back}</a>
            </p>
          </>
        )}
      </main>
      <footer>
        {t.versions} api <span data-testid="api-version">{api.version}</span> (
        <span data-testid="api-health">{health}</span>
        ), web <span data-testid="web-version">{__APP_VERSION__}</span>, ssr{" "}
        <span data-testid="ssr-version">{config.ssrVersion || "development"}</span>
      </footer>
    </>
  );
}

export function App({ config }: { config: AppConfig }) {
  const register = useMemo(() => new Register(config.apiUrl), [config.apiUrl]);
  return (
    <RegisterContext value={register}>
      <Screens config={config} />
    </RegisterContext>
  );
}
