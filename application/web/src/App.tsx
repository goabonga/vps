// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import type { AppConfig } from "./config";
import { Home } from "./quatorze/Home";
import { Kitchen } from "./quatorze/Kitchen";
import { PrintView } from "./quatorze/PrintView";
import { PublicView } from "./quatorze/PublicView";
import { type Route, readRoute } from "./quatorze/route";

export function App({ config }: { config: AppConfig }) {
  const [route, setRoute] = useState(() => readRoute(window.location.hash));

  useEffect(() => {
    const change = () => {
      setRoute(readRoute(window.location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  return <Page route={route} apiUrl={config.apiUrl} />;
}

function Page({ route, apiUrl }: { route: Route; apiUrl: string }) {
  switch (route.page) {
    case "kitchen":
      return (
        <Kitchen
          key={route.secret}
          apiUrl={apiUrl}
          secret={route.secret}
          view={route.view}
          id={route.id}
        />
      );
    case "print":
      return (
        <PrintView
          key={`${route.menu}/${route.number}`}
          apiUrl={apiUrl}
          menu={route.menu}
          number={route.number}
        />
      );
    case "public":
      return <PublicView key={route.code} apiUrl={apiUrl} code={route.code} />;
    default:
      return <Home apiUrl={apiUrl} />;
  }
}
