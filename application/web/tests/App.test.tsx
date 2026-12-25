// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { detail, FRENCH, SECRET, site } from "./site";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

type Answer = { status?: number; body?: unknown };

/** Answers each request with what the test gives it, and keeps what was asked. */
function serve(answers: Record<string, Answer>) {
  const asked: { call: string; body: unknown; secret: string | null }[] = [];
  const all: Record<string, Answer> = {
    "GET /health": { body: { status: "ok" } },
    "GET /version": { body: { version: "9.9.9" } },
    "GET /reprise/site": { body: site },
    "GET /reprise/faults/1": { body: detail },
    ...answers,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit = {}) => {
      const { pathname, search } = new URL(url);
      const call = `${options.method ?? "GET"} ${pathname.replace("/api", "")}${search}`;
      const secret = new Headers(options.headers).get("Authorization");
      asked.push({ call, secret, body: options.body && JSON.parse(String(options.body)) });
      const { status = 200, body } = all[call] ?? { status: 404, body: {} };
      const text = status === 204 ? null : JSON.stringify(body);
      return Promise.resolve(new Response(text, { status }));
    }),
  );
  return asked;
}

function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
  window.location.hash = "";
});
afterEach(() => vi.unstubAllGlobals());

describe("the state of the services", () => {
  it("shows the health and the versions", async () => {
    serve({});
    render(<App config={config} />);

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer", async () => {
    serve({ "GET /health": { status: 503 }, "GET /version": { status: 503 } });
    render(<App config={config} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
  });
});

describe("the first page", () => {
  it("opens the example in one click", async () => {
    serve({ "POST /reprise/example": { status: 201, body: { secret: SECRET } } });
    render(<App config={config} />);

    fireEvent.click(screen.getByRole("button", { name: "Open the example" }));

    await waitFor(() => expect(window.location.hash).toBe(`#${SECRET}`));
    expect(await screen.findByRole("heading", { level: 1, name: "The shop" })).toHaveFocus();
  });

  it("says why a site cannot be created", async () => {
    serve({
      "POST /reprise/sites": { status: 429, body: { detail: { code: "too_many_requests" } } },
    });
    render(<App config={config} />);

    fireEvent.change(screen.getByLabelText("Name of the site"), { target: { value: "A" } });
    fireEvent.click(screen.getByRole("button", { name: "Follow this site" }));

    expect(await screen.findByText(/Too many requests/)).toHaveAttribute("role", "alert");
  });
});

describe("the faults of a site", () => {
  it("puts each fault in its place, and sends the secret in a header only", async () => {
    window.location.hash = SECRET;
    const asked = serve({});
    render(<App config={config} />);

    const open = await screen.findByRole("region", { name: "To correct" });
    const titles = within(open)
      .getAllByRole("heading", { level: 3 })
      .map((one) => one.textContent);
    // What came back is first.
    expect(titles[0]).toContain("Field without a label");
    expect(titles).toHaveLength(5);
    const fixed = screen.getByRole("region", { name: "Corrected" });
    // The one that may be somewhere else is not said to be corrected.
    expect(within(fixed).getAllByRole("heading", { level: 3 })).toHaveLength(1);
    expect(screen.getByText(/Measured by hand/)).toBeInTheDocument();
    const call = asked.find((one) => one.call === "GET /reprise/site");
    expect(call?.secret).toBe(`Bearer ${SECRET}`);
    expect(asked.some((one) => one.call.includes(SECRET))).toBe(false);
  });

  it("says the thread in words, and the language of the words of a tool", async () => {
    window.location.hash = SECRET;
    serve({});
    render(<App config={config} />);

    await screen.findByRole("region", { name: "To correct" });
    expect(
      screen.getAllByText("10 January 2026: present; 12 February 2026: corrected").length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(FRENCH)).toHaveAttribute("lang", "fr");
  });

  it("asks a person whether two faults are the same one", async () => {
    window.location.hash = SECRET;
    const asked = serve({ "POST /reprise/faults/6/likeness": { body: { number: 5 } } });
    render(<App config={config} />);

    fireEvent.click(await screen.findByRole("button", { name: /Yes, the same/ }));

    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1, name: "The shop" })).toHaveFocus(),
    );
    const call = asked.find((one) => one.call.startsWith("POST"));
    expect(call?.body).toEqual({ number: 5, same: true });
    expect(screen.getByRole("status")).toHaveTextContent("the same fault");
  });

  it("gives a reader nothing to change", async () => {
    window.location.hash = SECRET;
    serve({ "GET /reprise/site": { body: { ...site, role: "reader" } } });
    render(<App config={config} />);

    await screen.findByRole("region", { name: "To correct" });
    expect(screen.queryByRole("link", { name: "Send a report" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Yes, the same/ })).toBeNull();
    go(`${SECRET}/fault/1`);
    await screen.findByRole("region", { name: "Where it is" });
    expect(screen.queryByRole("button", { name: "Save the note" })).toBeNull();
  });

  it("says that a link opens nothing", async () => {
    window.location.hash = SECRET;
    const body = { detail: { code: "unknown_link" } };
    serve({ "GET /reprise/site": { status: 401, body } });
    render(<App config={config} />);

    expect(await screen.findByText(/This link opens nothing/)).toBeInTheDocument();
  });
});

describe("a fault", () => {
  it("tells where it is, how it was recognised, and takes a note", async () => {
    window.location.hash = `${SECRET}/fault/1`;
    const asked = serve({ "POST /reprise/faults/1/notes": { status: 201, body: {} } });
    render(<App config={config} />);

    expect(await screen.findByText(/84% alike/)).toBeInTheDocument();
    expect(screen.getByText(/the rule accepts it now/)).toBeInTheDocument();
    const text = screen.getByLabelText("Explanation (optional)");
    fireEvent.click(screen.getByLabelText("It is not a fault, and here is why"));
    expect(screen.getByLabelText("Explanation (required)")).toBe(text);
    fireEvent.change(text, { target: { value: "A script names it" } });
    fireEvent.click(screen.getByRole("button", { name: "Save the note" }));

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Noted"));
    expect(asked.find((one) => one.call.startsWith("POST"))?.body).toEqual({
      kind: "dismissed",
      text: "A script names it",
      author: "",
    });
  });
});

describe("a report", () => {
  it("is made of several files, and says what it changes", async () => {
    window.location.hash = `${SECRET}/send`;
    const told = { number: 3, components: 2, new: [], asked: [], fixed: [4], alike: [] };
    const asked = serve({
      "POST /reprise/reports": { status: 201, body: { ...told, returned: [1] } },
    });
    render(<App config={config} />);

    const files = ["/", "/shop"].map(
      (url) => new File([JSON.stringify({ url, violations: [], extra: 1 })], "a.json"),
    );
    const input = await screen.findByLabelText(/JSON files/);
    fireEvent.change(input, { target: { files } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByText(/1 fault came back/)).toBeInTheDocument();
    expect(screen.getByText(/1 fault is corrected/)).toBeInTheDocument();
    const sent = asked.find((one) => one.call.startsWith("POST"))?.body;
    expect(sent).toMatchObject([{ url: "/" }, { url: "/shop" }]);
    expect(JSON.stringify(sent)).not.toContain("extra");
  });

  it("names the file that cannot be read", async () => {
    window.location.hash = `${SECRET}/send`;
    serve({});
    render(<App config={config} />);

    const input = await screen.findByLabelText(/JSON files/);
    fireEvent.change(input, { target: { files: [new File(["<html>"], "page.html")] } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByText(/“page.html” is not a JSON file/)).toBeInTheDocument();
  });
});

describe("the accessibility of the page itself", () => {
  const views: [string, string][] = [
    ["", "A fault is only corrected once the next report proves it."],
    [SECRET, "The shop"],
    [`${SECRET}/fault/1`, "Link without a name"],
    [`${SECRET}/send`, "Send a report"],
    [`${SECRET}/finding`, "Add a finding"],
    [`${SECRET}/state`, "State of the work"],
    [`${SECRET}/links`, "Links and deletion"],
  ];

  // The contrasts need a real browser: jsdom draws nothing.
  it.each(views)("axe finds nothing on %s", async (hash, title) => {
    window.location.hash = hash;
    serve({});
    render(<App config={config} />);
    await screen.findByRole("heading", { level: 1, name: (name) => name.startsWith(title) });
    await screen.findByText("healthy");

    const { violations } = await axe.run(document.body, {
      rules: { "color-contrast": { enabled: false } },
    });

    expect(violations.map((one) => `${one.id}: ${one.nodes[0]?.html}`)).toEqual([]);
  });

  it("names the page and gives it the focus when it changes", async () => {
    window.location.hash = SECRET;
    serve({});
    render(<App config={config} />);
    await screen.findByRole("heading", { level: 1 });

    go(`${SECRET}/finding`);

    const title = await screen.findByRole("heading", { level: 1, name: "Add a finding" });
    await waitFor(() => expect(title).toHaveFocus());
    expect(document.title).toBe("Add a finding | Reprise");
  });
});
