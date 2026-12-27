// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3", signUp: null };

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
    render(<App config={{ apiUrl: "", ssrVersion: "", signUp: null }} />);

    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
    await screen.findByText("healthy");
  });
});

/** The page with the sign-in, whose server answers `me` when it is asked who signed in. */
function open(me: Response, signUp = false, out = new Response("{}", { status: 503 })) {
  const asked = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>((url) =>
    Promise.resolve(url === "/api/me" ? me : url === "/sign-out" ? out : new Response("{}")),
  );
  vi.stubGlobal("fetch", asked);
  render(<App config={{ apiUrl: "", ssrVersion: "1.2.3", signUp }} />);
  return asked;
}

const somebody = () => Response.json({ id: "somebody", roles: [] });

describe("the account", () => {
  it("is not asked for when nobody signs in", async () => {
    const asked = serve(running);
    render(<App config={config} />);

    await screen.findByText("healthy");
    expect(asked.mock.calls.map(([url]) => url)).not.toContain("/api/me");
    expect(screen.queryByText("Sign in")).toBeNull();
  });

  it("leads to the accounts, without any form", async () => {
    open(new Response("{}", { status: 401 }));

    expect(await screen.findByText("Sign in")).toHaveAttribute("href", "/sign-in");
    expect(screen.queryByText("Create an account")).toBeNull();
    expect(document.querySelector("form, input")).toBeNull();
  });

  it("offers an account only when anybody may open one", async () => {
    open(new Response("{}", { status: 401 }), true);

    expect(await screen.findByText("Create an account")).toHaveAttribute("href", "/sign-up");
  });

  it("says who signed in, and asks with the header of our page", async () => {
    const asked = open(somebody());

    expect(await screen.findByTestId("person")).toHaveTextContent("somebody");
    const call = asked.mock.calls.find(([url]) => url === "/api/me");
    expect(call?.[1]?.headers).toEqual({ "X-Vps-Page": "1" });
  });

  it("says when nothing can tell, and does not offer to sign in", async () => {
    open(new Response("{}", { status: 503 }));

    expect(await screen.findByRole("alert")).toHaveTextContent("does not answer");
    expect(screen.queryByText("Sign in")).toBeNull();
  });

  it("goes to the accounts to end their session too", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    const next = "https://auth.test/logout";
    const asked = open(somebody(), false, Response.json({ next }));

    fireEvent.click(await screen.findByText("Sign out"));

    await waitFor(() => expect(assign).toHaveBeenCalledWith(next));
    const call = asked.mock.calls.find(([url]) => url === "/sign-out");
    expect(call?.[1]).toEqual({ method: "POST", headers: { "X-Vps-Page": "1" } });
  });

  it("does not say that it signed out when it did not", async () => {
    open(somebody());

    fireEvent.click(await screen.findByText("Sign out"));

    expect(await screen.findByRole("alert")).toHaveTextContent("does not answer");
  });
});
