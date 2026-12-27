// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

/** Answers each path of the api with a body, or with an error when it has none. */
function serve(bodies: Record<string, unknown>) {
  const fetchMock = vi.fn((url: string) => {
    const body = bodies[new URL(url, "http://page.test").pathname];
    return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 503 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const running = { "/api/health": { status: "ok" }, "/api/version": { version: "9.9.9" } };

// jsdom does not scroll.
beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("App", () => {
  it("shows the health and the version of the configured api", async () => {
    const fetchMock = serve(running);
    render(<App config={config} />);

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    const urls = fetchMock.mock.calls.map(([url]) => url);
    expect(urls).toEqual(["http://api.test/api/health", "http://api.test/api/version"]);
  });

  it("says when the api does not answer", async () => {
    serve({});
    render(<App config={config} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
  });

  it("does not call an api healthy when it says that it is not", async () => {
    serve({ ...running, "/api/health": { status: "failing" } });
    render(<App config={config} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
  });

  it("shows its version and the one of the server that rendered the page", async () => {
    serve(running);
    render(<App config={config} />);

    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
    await screen.findByText("healthy");
  });

  it("says that it runs in development when no server rendered the page", async () => {
    serve(running);
    render(<App config={{ apiUrl: "", ssrVersion: "" }} />);

    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
    await screen.findByText("healthy");
  });
});
