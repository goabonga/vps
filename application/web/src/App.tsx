// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useSyncExternalStore } from "react";

import type { AppConfig } from "./config";
import { CratePage } from "./CratePage";
import { HomePage } from "./HomePage";
import { parse } from "./route";
import { ServiceState } from "./ServiceState";
import { ShedPage } from "./ShedPage";

function subscribe(changed: () => void): () => void {
  const moved = () => {
    window.scrollTo(0, 0);
    changed();
  };
  window.addEventListener("hashchange", moved);
  return () => window.removeEventListener("hashchange", moved);
}

export function App({ config }: { config: AppConfig }) {
  const route = parse(useSyncExternalStore(subscribe, () => location.hash));
  return (
    <>
      {route.screen === "home" ? (
        <HomePage apiUrl={config.apiUrl} />
      ) : route.screen === "crate" ? (
        <CratePage key={route.tag} apiUrl={config.apiUrl} tag={route.tag} />
      ) : (
        <ShedPage key={route.key} apiUrl={config.apiUrl} route={route} />
      )}
      {route.screen === "home" && (
        <footer>
          <ServiceState config={config} />
        </footer>
      )}
    </>
  );
}
