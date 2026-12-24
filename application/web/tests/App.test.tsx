// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { catalogue, serve } from "./shop";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

function open(address = "#/") {
  window.location.hash = address;
  return render(<App config={config} />);
}

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => vi.unstubAllGlobals());

describe("the versions of the site", () => {
  it("shows the health and the version of the configured api", async () => {
    serve({});
    open();

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer", async () => {
    const away = { "GET /api/health": undefined, "GET /api/version": undefined };
    serve({ ...away, "GET /catalogue": undefined });
    open();

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
    expect(await screen.findByRole("alert")).toBeVisible();
  });

  it("does not call an api healthy when it says that it is not", async () => {
    serve({ "GET /api/health": { status: "failing" } });
    open();

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
  });

  it("says that it runs in development when no server rendered the page", async () => {
    serve({});
    render(<App config={{ apiUrl: "", ssrVersion: "" }} />);

    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
    await screen.findByText("healthy");
  });
});

describe("the catalogue", () => {
  it("shows the solutions, the two prices and what the year saves", async () => {
    serve({});
    open();

    const list = await screen.findByRole("heading", { name: "The catalogue" });
    const section = list.closest("section")!;
    expect(within(section).getAllByRole("listitem")).toHaveLength(2);
    expect(within(section).getByText("1.10.0")).toBeVisible();
    expect(screen.getByText(/€38 less/)).toBeVisible();
    expect(screen.getByText("Example prices.")).toBeVisible();
  });

  it("gives the free solution without an account", async () => {
    serve({});
    open("#/solution/ubuntu-server");

    expect(await screen.findByRole("link", { name: /Download 1.0.0/ })).toHaveAttribute(
      "href",
      "http://api.test/api/chevetre/samples/ubuntu-server/1.0.0",
    );
  });

  it("does not offer to pay while the payment is closed", async () => {
    serve({ "GET /catalogue": { ...catalogue, open: { accounts: false, payment: false } } });
    open();

    expect(await screen.findByText(/The payment is not open/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Choose the year" })).toBeNull();
  });

  it("gives the commands that check a package", async () => {
    serve({});
    open("#/solution/ubuntu-server");

    const commands = await screen.findByLabelText("Check version 1.0.0");
    expect(commands).toHaveTextContent('chevetre namespaces="chevetre" ssh-ed25519 AAAAkey');
    expect(commands).toHaveTextContent("-s ubuntu-server-1.0.0.zip.sig < ubuntu-server-1.0.0.zip");
  });

  it("knows the pages that do not exist", async () => {
    serve({});
    open("#/solution/ailleurs");

    expect(await screen.findByText("This page does not exist")).toBeVisible();
  });
});

describe("the documentation", () => {
  it("is read on the page, with its other pages", async () => {
    const doc = { title: "Installation", text: "# Installation\n\nRead [this](settings.md)." };
    serve({ "GET /docs/ubuntu-server/1.0.0/installation": doc });
    open("#/solution/ubuntu-server/1.0.0/installation");

    expect(await screen.findByRole("link", { name: "this" })).toHaveAttribute(
      "href",
      "#/solution/ubuntu-server/1.0.0/settings",
    );
    expect(screen.getAllByRole("heading", { name: "Installation" })).toHaveLength(1);
  });
});

it("marks what the owner must write in the legal pages", async () => {
  serve({});
  open("#/legal");

  expect((await screen.findAllByText(/TO COMPLETE/)).length).toBeGreaterThan(3);
});
