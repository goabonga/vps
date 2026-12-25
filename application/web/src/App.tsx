// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import { type Account, Api, type ApiState, type Catalogue, explain, fetchApiState } from "./api";
import type { AppConfig } from "./config";
import { AccountPage, Paid } from "./pages/AccountPage";
import { DocRefused, Download } from "./pages/Delivery";
import { Home } from "./pages/Home";
import { Cancel, Withdraw } from "./pages/Leave";
import { Legal } from "./pages/Legal";
import { OpenLink, SignIn } from "./pages/SignIn";
import { DocPage, SolutionPage } from "./pages/SolutionPage";
import { Subscribe } from "./pages/Subscribe";
import { useRoute } from "./route";
import { useAccount } from "./session";
import { Notice } from "./ui";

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
    <details>
      <summary>Versions of the site</summary>
      <dl className="site">
        <dt>api</dt>
        <dd data-testid="api-health">{health}</dd>
        <dt>api version</dt>
        <dd data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</dd>
        <dt>web version</dt>
        <dd data-testid="web-version">{__APP_VERSION__}</dd>
        <dt>ssr version</dt>
        <dd data-testid="ssr-version">{config.ssrVersion || "development"}</dd>
      </dl>
    </details>
  );
}

function NotFound() {
  return (
    <section className="narrow">
      <h1>This page does not exist</h1>
      <p>
        <a href="#/">Back to the catalogue</a>
      </p>
    </section>
  );
}

function Pages({ api, catalogue, route }: { api: Api; catalogue: Catalogue; route: string[] }) {
  const { account, error, refresh, signedIn, signedOut } = useAccount(api);
  const [page = "", first, second, third] = route;
  const shared = { api, catalogue, refresh };

  /** The pages that need to know who is there. */
  function withAccount(show: (account: Account | null) => ReactNode) {
    if (account === undefined) {
      return error ? <Notice kind="error">{error}</Notice> : <p role="status">Loading…</p>;
    }
    return show(account);
  }

  switch (page) {
    case "":
      return <Home catalogue={catalogue} api={api} />;
    case "solution": {
      const solution = catalogue.solutions.find((one) => one.slug === first);
      const version = solution?.versions.find((one) => one.number === second);
      if (!solution || (second && !(version && third))) {
        return <NotFound />;
      }
      return version ? (
        <DocPage
          api={api}
          solution={solution}
          version={version}
          page={third}
          account={account}
          refused={(code) =>
            ["signed-out", "no-access", "delivery"].includes(code) ? (
              <DocRefused {...shared} code={code} />
            ) : null
          }
        />
      ) : (
        <SolutionPage
          solution={solution}
          catalogue={catalogue}
          download={(former) => (
            <Download {...shared} solution={solution} account={account} former={former} />
          )}
        />
      );
    }
    case "sign-in":
      return first ? (
        <OpenLink key={first} api={api} secret={first} onSignedIn={signedIn} />
      ) : (
        <SignIn api={api} catalogue={catalogue} />
      );
    case "subscribe":
      return withAccount((someone) => (
        <Subscribe key={first} api={api} catalogue={catalogue} account={someone} wanted={first} />
      ));
    case "account":
      return withAccount((someone) =>
        !someone ? (
          <SignIn api={api} catalogue={catalogue} />
        ) : first === "payment" ? (
          <Paid account={someone} refresh={refresh} />
        ) : (
          <AccountPage {...shared} account={someone} onSignedOut={signedOut} />
        ),
      );
    case "cancel":
      return withAccount((someone) => <Cancel {...shared} account={someone} />);
    case "withdraw":
      return withAccount((someone) => <Withdraw {...shared} account={someone} />);
    case "terms":
    case "legal":
    case "privacy":
      return <Legal page={page} catalogue={catalogue} />;
    default:
      return <NotFound />;
  }
}

export function App({ config }: { config: AppConfig }) {
  const api = useMemo(() => new Api(config.apiUrl), [config.apiUrl]);
  const [catalogue, setCatalogue] = useState<Catalogue>();
  const [error, setError] = useState("");
  const route = useRoute();
  const main = useRef<HTMLElement>(null);
  const address = route.join("/");
  const former = useRef(address);

  useEffect(() => {
    const controller = new AbortController();
    api
      .get<Catalogue>("/catalogue", controller.signal)
      .then(setCatalogue)
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) {
          setError(explain(failure));
        }
      });
    return () => controller.abort();
  }, [api]);

  // As a new page would: from its top, and said by the screen readers.
  useEffect(() => {
    if (former.current !== address) {
      former.current = address;
      window.scrollTo(0, 0);
      main.current?.focus();
    }
  }, [address]);

  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(event) => {
          // The address after "#" is the one of the page.
          event.preventDefault();
          main.current?.focus();
        }}
      >
        Skip to the content
      </a>
      <header className="site-header">
        <a href="#/" className="name">
          Chevêtre
        </a>
        <nav aria-label="Main">
          <a href="#/subscribe">Subscription</a>
          <a href="#/account">My account</a>
        </nav>
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        {catalogue ? (
          <Pages api={api} catalogue={catalogue} route={route} />
        ) : error ? (
          <Notice kind="error">{error}</Notice>
        ) : (
          <p role="status">Reading the catalogue…</p>
        )}
      </main>
      <footer>
        <nav aria-label="Information">
          <a href="#/cancel">Cancel your contract</a>
          <a href="#/withdraw">Withdraw from contract here</a>
          <a href="#/terms">Terms of sale</a>
          <a href="#/privacy">Your data</a>
          <a href="#/legal">Legal notice</a>
        </nav>
        <Versions config={config} />
      </footer>
    </>
  );
}
