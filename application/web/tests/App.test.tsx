// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { REPORT } from "./report";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

/** Answers each path of the api with a body, or with an error when it has none. */
function serve(bodies: Record<string, unknown>) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetchMock = vi.fn((url: string, options?: RequestInit) => {
    void options;
    const body = bodies[new URL(url, "http://page.test").pathname];
    return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 503 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const running = { "/api/health": { status: "ok" }, "/api/version": { version: "9.9.9" } };

afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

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

const CHECK = "/api/recto/check";
const EXAMPLE = "/api/recto/examples/workshop-to-correct.pdf";

async function openExample() {
  const fetchMock = serve({ ...running, [EXAMPLE]: "%PDF-", [CHECK]: REPORT });
  render(<App config={config} />);
  fireEvent.click(screen.getByText("The invoice of a cabinetmaker"));
  await screen.findByRole("heading", { level: 1, name: /1 fault to correct/ });
  return fetchMock;
}

describe("a report", () => {
  it("opens an example in one click, and compares its two faces", async () => {
    await openExample();

    const row = screen.getByRole("row", { name: /Amount due/ });
    expect(within(row).getByText("1 324,00")).toBeInTheDocument();
    expect(within(row).getByText("1,824.00")).toBeInTheDocument();
    expect(within(row).getByText("Contradiction")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
  });

  it("marks the page, and turns the sheet when only the XML has the place", async () => {
    await openExample();
    expect(screen.getByAltText("Page 1 of the PDF")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Correction 1/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Correction 2/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /the electronic address of the customer/ }));

    expect(screen.queryByAltText("Page 1 of the PDF")).toBeNull();
    expect(screen.getByRole("button", { name: "Correction 2" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Verso: the XML" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("copies a message with the places of the faults", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    await openExample();

    fireEvent.click(screen.getByRole("button", { name: /Copy the message/ }));

    await screen.findByText(/Copied/);
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining("/a/payable (line 115)"));
  });

  it("does not promise anything when it finds nothing", async () => {
    serve({
      ...running,
      [EXAMPLE]: "%PDF-",
      [CHECK]: { ...REPORT, faults: [], errors: 0, warnings: 0 },
    });
    render(<App config={config} />);
    fireEvent.click(screen.getByText("The invoice of a cabinetmaker"));

    await screen.findByRole("heading", { name: "No fault found" });
    expect(screen.getByText(/not a guarantee of/)).toBeInTheDocument();
  });

  it("explains why a file is refused", async () => {
    serve(running);
    vi.stubGlobal("fetch", (url: string) =>
      Promise.resolve(
        url.endsWith("/check")
          ? new Response('{"detail":{"code":"xml_broken","line":12}}', { status: 422 })
          : new Response("{}"),
      ),
    );
    render(<App config={config} />);

    fireEvent.change(screen.getByLabelText(/Choose an invoice/), {
      target: { files: [new File(["<a>"], "a.xml")] },
    });

    expect(await screen.findByText(/not well formed.*line 12/)).toBeInTheDocument();
  });
});

describe("a logbook", () => {
  const log = { name: "My tool", deleted_on: "2027-12-24", titles: {}, checks: [] };

  it("is opened by the key of the address, that is only sent as a header", async () => {
    window.location.hash = "#/log/recto_key_abc";
    const fetchMock = serve({ ...running, "/api/recto/log": log });
    render(<App config={config} />);

    expect(await screen.findByRole("heading", { name: "My tool" })).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith("/log"));
    expect(call?.[1]?.headers).toEqual({ Authorization: "Bearer recto_key_abc" });
    expect(fetchMock.mock.calls.every(([url]) => !url.includes("recto_key"))).toBe(true);
  });

  it("asks before it deletes everything", async () => {
    window.location.hash = "#/log/recto_key_abc";
    const fetchMock = serve({ ...running, "/api/recto/log": log });
    render(<App config={config} />);

    fireEvent.click(await screen.findByRole("button", { name: "Delete this logbook…" }));
    const deletes = () =>
      fetchMock.mock.calls.filter(([, options]) => options?.method === "DELETE");
    expect(deletes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Delete the logbook" }));

    await waitFor(() => expect(window.location.hash).toBe("#/"));
    expect(deletes()).toHaveLength(1);
  });

  it("shows an example without the api", async () => {
    window.location.hash = "#/sample-log";
    serve(running);
    render(<App config={config} />);

    expect(screen.getByRole("row", { name: /Amount due.*3 of 9/ })).toBeInTheDocument();
    await screen.findByText("healthy");
  });
});
