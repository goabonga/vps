// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { readConfig } from "../src/config";

function page(html: string): ParentNode {
  const root = document.createElement("div");
  root.innerHTML = html;
  return root;
}

describe("readConfig", () => {
  it("reads the configuration the page carries", () => {
    const root = page(
      '<script id="app-config" type="application/json">' +
        '{"apiUrl": "http://api.test", "ssrVersion": "1.2.3"}</script>',
    );

    expect(readConfig(root)).toEqual({
      apiUrl: "http://api.test",
      ssrVersion: "1.2.3",
      signUp: null,
    });
  });

  it("defaults to the origin of the page", () => {
    expect(readConfig(page(""))).toEqual({ apiUrl: "", ssrVersion: "", signUp: null });
  });

  it("reads whether anybody may open an account", () => {
    const root = page('<script id="app-config" type="application/json">{"signUp": false}</script>');

    expect(readConfig(root).signUp).toBe(false);
  });
});
