// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { link } from "../src/route";
import { building, explained, handover, log, SECRET, shares } from "./data";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };
const running = { "GET /api/health": { status: "ok" }, "GET /api/version": { version: "9.9.9" } };
const opened = {
  ...running,
  "GET /building": building,
  "GET /shares": shares,
  "GET /entries": log,
  "GET /expenses": [],
};
const covered = {
  works: [
    {
      entry: log.entries[0]!.id,
      title: "New roof",
      company: "Toits & Fils",
      paper: "Red folder",
      damage_insurance: "",
      guarantees: [{ guarantee: "ten_year", until: "2030-01-10", runs: true }],
    },
  ],
  contracts: [],
};

/** Answers each route with a body, and an error 503 without one. Gives what was sent. */
function serve(bodies: Record<string, unknown>, status = 503) {
  const fetchMock = vi.fn((url: string, options: RequestInit = {}) => {
    const path = new URL(url).pathname.replace("/api/building-log", "");
    const body = bodies[`${options.method ?? "GET"} ${path}`];
    const detail = { detail: { code: status === 401 ? "unknown_link" : "unavailable" } };
    return Promise.resolve(
      body === null
        ? new Response(null, { status: 204 })
        : new Response(JSON.stringify(body ?? detail), { status: body ? 200 : status }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return (route: string) =>
    fetchMock.mock.calls
      .filter(([url, options]) => `${options?.method} ${url}`.endsWith(route))
      .map(([, options]) => ({
        body: options?.body ? (JSON.parse(options.body as string) as unknown) : undefined,
        headers: options?.headers as Record<string, string>,
      }));
}

function show(hash: string) {
  window.location.hash = hash;
  return render(<App config={config} />);
}

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the state of the services", () => {
  it("shows the health and the versions", async () => {
    serve(running);
    show("");

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer, or is not healthy", async () => {
    serve({});
    show("");

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
  });
});

describe("the first page", () => {
  it("creates a building, and tells to keep its link", async () => {
    const sent = serve({ ...opened, "POST /buildings": { secret: SECRET } });
    show("");

    fireEvent.change(screen.getByLabelText("Its name or its address"), {
      target: { value: "12 rue Haute" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));

    const kept = await screen.findByLabelText(/Keep this link/);
    expect(kept).toHaveValue(`${window.location.origin}/${link(SECRET)}`);
    expect(sent("/buildings")[0]!.body).toEqual({ name: "12 rue Haute" });
    expect(sent("/building")[0]!.headers.Authorization).toBe(`Bearer ${SECRET}`);
    fireEvent.click(screen.getByRole("button", { name: "It is kept" }));
    expect(screen.queryByLabelText(/Keep this link/)).not.toBeInTheDocument();
  });

  it("takes a handover file, and refuses another one", async () => {
    const sent = serve({ ...opened, "POST /buildings/handover": { secret: SECRET } });
    show("");
    const input = screen.getByLabelText("The handover file");

    fireEvent.change(input, { target: { files: [new File(["<p>Photo</p>"], "a.html")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("is not a handover");
    expect(sent("/buildings/handover")).toHaveLength(0);

    const file = new File([JSON.stringify(handover)], "a.json");
    fireEvent.change(input, { target: { files: [file] } });
    await screen.findByLabelText(/Keep this link/);
    expect(sent("/buildings/handover")[0]!.body).toEqual(handover);
  });
});

describe("a building", () => {
  it("says why a link opens nothing", async () => {
    serve(running, 401);
    show(link(SECRET));

    expect(await screen.findByRole("alert")).toHaveTextContent("This link opens nothing");
  });

  it("tells what is late, and who to ask for the part that breaks", async () => {
    serve({ ...opened, "GET /coverage": covered });
    show(link(SECRET));

    expect(await screen.findByText("30 days late")).toBeInTheDocument();
    const roof = screen.getByRole("button", { name: /Roof/ });
    expect(roof).toHaveTextContent("guarantee runs");
    fireEvent.click(roof);

    expect(roof).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByText(/to claim before/)).toHaveTextContent("10 January 2030");
    expect(screen.getByText(/A date that still runs does not prove/)).toBeInTheDocument();
  });

  it("shows who owes what and what still runs, before anything is written", async () => {
    const sent = serve({
      ...opened,
      "POST /expenses/preview": { ...explained, coverage: covered },
      "POST /expenses": { id: "x" },
    });
    show(link(SECRET, "expenses"));
    fireEvent.click(await screen.findByRole("button", { name: "Share an expense" }));
    // The key whose shares do not add up is not offered.
    expect(screen.queryByRole("option", { name: /Wrong/ })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Expense"), { target: { value: "Tiles" } });
    fireEvent.change(screen.getByLabelText("Amount in euros"), { target: { value: "10.01" } });
    fireEvent.click(screen.getByRole("button", { name: "See who owes what" }));

    expect(await screen.findByText(/a guarantee still runs/)).toBeInTheDocument();
    const row = screen.getByRole("row", { name: /Upper/ });
    expect(within(row).getByText("+ 1")).toBeInTheDocument();
    expect(row.textContent!.replace(/\s/g, "")).toContain("667/1,000+1€6.68");
    expect(sent("/expenses/preview")[0]!.body).toMatchObject({ cents: 1001, key: 3 });
    expect(sent("POST http://api.test/api/building-log/expenses")).toHaveLength(0);

    // Another amount: what was computed does not hold any more.
    fireEvent.change(screen.getByLabelText("Amount in euros"), { target: { value: "10.02" } });
    expect(screen.queryByText("Save this sharing")).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/This is a refund/));
    fireEvent.click(screen.getByRole("button", { name: "See who owes what" }));
    fireEvent.click(await screen.findByText("Save this sharing"));
    await waitFor(() =>
      expect(sent("POST http://api.test/api/building-log/expenses")[0]!.body).toMatchObject({
        cents: -1002,
      }),
    );
  });

  it("tells how many shares are missing", async () => {
    const sent = serve({ ...opened, "PUT /shares": null });
    show(link(SECRET, "shares"));

    expect(await screen.findByText("2 missing")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Wrong, share of Upper"), { target: { value: "667" } });
    expect(screen.queryByText(/missing/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save the lots" }));
    await waitFor(() =>
      expect(sent("PUT http://api.test/api/building-log/shares")).toHaveLength(1),
    );
    expect(sent("PUT http://api.test/api/building-log/shares")[0]!.body).toEqual({
      lots: shares.lots,
      keys: [
        { id: 3, name: "General", total: 1000, shares: [333, 667] },
        { id: 4, name: "Wrong", total: 1000, shares: [333, 667] },
      ],
    });
  });

  it("adds a check that was done", async () => {
    const check = log.entries[1]!;
    const sent = serve({ ...opened, [`PUT /entries/${check.id}`]: null });
    show(link(SECRET, "entry", check.id));

    fireEvent.change(await screen.findByLabelText("Done on"), { target: { value: "2026-12-20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(sent(`/entries/${check.id}`)).toHaveLength(1));
    expect(sent(`/entries/${check.id}`)[0]!.body).toEqual({
      kind: "check",
      part: "lift",
      title: "Inspection of the lift",
      company: "",
      paper: "",
      note: "",
      every: 60,
      done_on: ["2021-11-24", "2026-12-20"],
    });
  });

  it("offers nothing to change to who only reads", async () => {
    serve({ ...opened, "GET /building": { ...building, editor: false } });
    show(link(SECRET, "expenses"));

    expect(await screen.findByText(/This link changes nothing/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Share an expense" })).not.toBeInTheDocument();
  });

  it("asks once more before it deletes everything", async () => {
    const sent = serve({ ...opened, "DELETE /building": null });
    show(link(SECRET, "handover"));

    fireEvent.click(await screen.findByRole("button", { name: "Delete the building" }));
    expect(sent("DELETE http://api.test/api/building-log/building")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete the building" }));

    expect(await screen.findByText(/Before you pay for the repair/)).toBeInTheDocument();
    expect(sent("DELETE http://api.test/api/building-log/building")).toHaveLength(1);
  });
});
