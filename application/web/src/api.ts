// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the page shows of the api. */
export interface ApiState {
  healthy: boolean;
  version: string;
}

async function get(url: string, signal: AbortSignal): Promise<Record<string, string>> {
  const response = await fetch(url, { signal });
  if (!response.ok) {
    throw new Error(`GET ${url} answered ${response.status}`);
  }
  return (await response.json()) as Record<string, string>;
}

/** Asks the api for its health and its version; fails when it does not answer. */
export async function fetchApiState(apiUrl: string, signal: AbortSignal): Promise<ApiState> {
  const [health, version] = await Promise.all([
    get(`${apiUrl}/api/health`, signal),
    get(`${apiUrl}/api/version`, signal),
  ]);
  return { healthy: health.status === "ok", version: version.version ?? "" };
}
