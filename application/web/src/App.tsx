// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { useEffect, useRef, useState } from "react";

import type { AppConfig } from "./config";
import { linkTo, readRoute } from "./route";
import { Search } from "./Search";
import { Technical } from "./Technical";
import { TownPage } from "./TownPage";

function Mark() {
  return (
    <svg className="mark" viewBox="0 0 32 40" aria-hidden="true">
      <path d="M11 2h10M12 2v9c0 4-8 8-8 17 0 6 4 10 12 10s12-4 12-10c0-9-8-13-8-17V2" />
      <path d="M5 27h22" />
      <path d="M12 21h4M11 24h3" />
    </svg>
  );
}

function Home({ apiUrl }: { apiUrl: string }) {
  return (
    <>
      <h1>French tap water, as the analyses tell it</h1>
      <p className="lead">
        The French state analyses the water of every town and publishes everything. Choose a town:
        here are the last results, what exceeds a limit and since when, and what nobody looked for.
      </p>
      <Search apiUrl={apiUrl} />
      <p>
        <a className="example" href={linkTo("example")}>
          See the example
        </a>{" "}
        an invented town, with two networks.
      </p>
      <section className="rules">
        <h2>Four rules to read them</h2>
        <dl>
          <dt>A limit and a reference are two things.</dt>
          <dd>A limit is an obligation. A reference is a guide mark for the operator.</dd>
          <dt>“Not looked for” does not mean “good”.</dt>
          <dd>
            A substance that is missing from the results is shown as such, with the date when
            somebody last looked for it.
          </dd>
          <dt>“Less than” is not zero.</dt>
          <dd>
            It is the smallest number that the laboratory can read. It is sometimes higher than the
            limit.
          </dd>
          <dt>A town may have several waters.</dt>
          <dd>Each network has its sheet, with the age of its last sample.</dd>
        </dl>
      </section>
    </>
  );
}

export function App({ config }: { config: AppConfig }) {
  const [hash, setHash] = useState(window.location.hash);
  const main = useRef<HTMLElement>(null);
  const embedded = window.location.pathname === "/embed";
  const route = readRoute(hash);

  useEffect(() => {
    const read = () => {
      setHash(window.location.hash);
      window.scrollTo(0, 0);
      // A screen reader starts again from the new content.
      main.current?.focus();
    };
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  const content = route.town ? (
    <TownPage key={route.town} apiUrl={config.apiUrl} route={route} embedded={embedded} />
  ) : (
    <Home apiUrl={config.apiUrl} />
  );
  if (embedded) {
    return <main className="embedded">{content}</main>;
  }
  return (
    <>
      <header className="top">
        <a href="#/">
          <Mark /> Carafe
        </a>
      </header>
      <main ref={main} tabIndex={-1}>
        {content}
      </main>
      <footer className="bottom">
        <p>
          Data:{" "}
          <a href="https://www.data.gouv.fr/datasets/resultats-du-controle-sanitaire-de-leau-distribuee-commune-par-commune/">
            sanitary control of the water
          </a>
          , French ministry of health, through{" "}
          <a href="https://hubeau.eaufrance.fr/page/api-qualite-eau-potable">Hub'Eau</a>, Licence
          Ouverte 2.0 (an open licence). They are published one to two months late. Carafe is an
          independent site, without an account or tracking, which gives no health advice.
        </p>
        <Technical config={config} />
      </footer>
    </>
  );
}
