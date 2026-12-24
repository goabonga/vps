// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { Client, type Trade } from "./client";
import type { AppConfig } from "./config";
import { ExamplePage } from "./ExamplePage";
import { Home } from "./Home";
import { readRoute, useHash } from "./route";
import { SpacePage } from "./SpacePage";
import { State } from "./State";

export function App({ config }: { config: AppConfig }) {
  const client = useMemo(() => new Client(config.apiUrl), [config.apiUrl]);
  const [trades, setTrades] = useState<Trade[]>([]);
  const route = readRoute(useHash());

  useEffect(() => {
    const controller = new AbortController();
    // The page still works without their names: State says that the api is away.
    client.trades(controller.signal).then(setTrades, () => undefined);
    return () => controller.abort();
  }, [client]);

  return (
    <>
      <header className="top">
        <a href="#" className="logo">
          Veillée
        </a>
        <p>French public contracts, sorted for craftspeople</p>
      </header>
      <main>
        {route.page === "home" && <Home client={client} trades={trades} />}
        {route.page === "example" && <ExamplePage client={client} trades={trades} />}
        {route.page === "space" && (
          <SpacePage key={route.key} client={client} link={route.key} trades={trades} />
        )}
      </main>
      <footer>
        <section aria-labelledby="limits">
          <h2 id="limits">What Veillée does not do</h2>
          <ul>
            <li>
              It only reads the BOAMP, the official bulletin of French public contracts. Buyers also
              publish elsewhere, above all the small contracts: a notice that is not here may still
              exist.
            </li>
            <li>
              It reads the notice, not the file. Only the rules of the consultation, which are in
              the file, count.
            </li>
            <li>
              It applies written rules, which are sometimes wrong. Each reason shows what it read,
              so that you can contradict it.
            </li>
            <li>
              It translates nothing: the words of the notices stay in French, as they were
              published.
            </li>
            <li>Distances are as the crow flies. This is neither legal advice nor a guarantee.</li>
          </ul>
        </section>
        <p className="fine">
          Source: BOAMP, <span lang="fr">Direction de l’information légale et administrative</span>{" "}
          (DILA),{" "}
          <a href="https://www.data.gouv.fr/datasets/api-boamp" target="_blank" rel="noreferrer">
            open data
          </a>{" "}
          under the Licence Ouverte 2.0, sorted and summed up here. Towns: geo.api.gouv.fr. An
          independent service, without any link with the administration.
        </p>
        <State config={config} />
      </footer>
    </>
  );
}
