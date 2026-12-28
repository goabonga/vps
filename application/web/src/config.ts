// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the server that renders the page tells the app. */
export interface AppConfig {
  /** Where the API is reached; empty for the origin of the page. */
  apiUrl: string;
  /** Version of the server that rendered the page; empty in development. */
  ssrVersion: string;
  /** Whether anybody may open an account; null when nobody signs in. */
  signUp: boolean | null;
  /** Whether the password is typed here, and not on the page of the accounts. */
  onPage: boolean;
}

/** Reads the configuration the page carries in its `app-config` script. */
export function readConfig(root: ParentNode = document): AppConfig {
  const text = root.querySelector("#app-config")?.textContent ?? "{}";
  const config = JSON.parse(text) as Partial<AppConfig>;
  return {
    apiUrl: config.apiUrl ?? "",
    ssrVersion: config.ssrVersion ?? "",
    signUp: config.signUp ?? null,
    onPage: config.onPage ?? false,
  };
}
