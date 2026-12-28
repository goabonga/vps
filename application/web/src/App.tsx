// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import { Account } from "./Account";
import type { AppConfig } from "./config";

export function App({ config }: { config: AppConfig }) {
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
    <main>
      <h1>vps</h1>
      <p>The application that runs in the cluster of the VPS.</p>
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
      {config.signUp !== null && <Account signUp={config.signUp} />}
    </main>
  );
}
// Try which tests this file starts.
