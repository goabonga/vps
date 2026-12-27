// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import type { Plan, View } from "../src/client";
import { link, type Tab } from "../src/route";
import { KEY, view } from "./example";

interface Call {
  method: string;
  path: string;
  headers: Record<string, string>;
  body?: { revision: number; plan: Plan };
}

/** An api that keeps one plan. A refusal is a status and a code, for the next writing. */
function serve() {
  const state = {
    view: view(),
    calls: [] as Call[],
    refusal: undefined as [number, string] | undefined,
  };
  const answer = (body: unknown, status = 200) =>
    Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit = {}) => {
      const call: Call = {
        method: init.method ?? "GET",
        path: new URL(url).pathname.replace("/api/rebours", ""),
        headers: init.headers as Record<string, string>,
        body: init.body ? (JSON.parse(init.body as string) as Call["body"]) : undefined,
      };
      state.calls.push(call);
      if (call.path === "/crops") {
        return answer([]);
      }
      if (call.path === "/plans/example") {
        return answer({ ...state.view, secret: KEY }, 201);
      }
      if (call.path === "/plan" && call.headers.Authorization !== `Bearer ${KEY}`) {
        return answer({ detail: { code: "unknown_link" } }, 401);
      }
      if (call.method === "PUT" && call.body) {
        if (state.refusal) {
          const [status, code] = state.refusal;
          return answer({ detail: { code } }, status);
        }
        const next: View = {
          ...state.view,
          revision: call.body.revision + 1,
          plan: call.body.plan,
        };
        state.view = next;
        return answer(next);
      }
      return call.method === "DELETE" ? answer(null, 204) : answer(state.view);
    }),
  );
  const written = () => state.calls.filter((call) => call.method === "PUT");
  return { state, written };
}

async function open(tab: Tab) {
  location.hash = link(KEY, tab);
  render(<App config={{ apiUrl: "http://api.test", ssrVersion: "" }} />);
  await screen.findByRole("heading", { level: 1, name: "Trial farm" });
}

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
  // jsdom has the element, not its window.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});

afterEach(() => {
  vi.unstubAllGlobals();
  location.hash = "";
});

describe("the home page", () => {
  it("opens the example in one click, its secret after the #", async () => {
    const { state } = serve();
    render(<App config={{ apiUrl: "http://api.test", ssrVersion: "" }} />);
    fireEvent.click(screen.getByRole("button", { name: "Open the example" }));

    await screen.findByRole("heading", { level: 1, name: "Trial farm" });
    expect(location.hash).toContain(KEY);
    expect(state.calls.every((call) => !call.path.includes(KEY))).toBe(true);
  });

  it("says when a link opens nothing", async () => {
    serve();
    location.hash = link(`${KEY}b`);
    render(<App config={{ apiUrl: "http://api.test", ssrVersion: "" }} />);

    expect(await screen.findByText(/This link opens no plan/)).toBeInTheDocument();
  });
});

describe("the promise", () => {
  it("starts with the first basket that lacks something, and says why", async () => {
    serve();
    await open("promise");

    expect(screen.getByRole("heading", { name: /Basket of W32/ })).toHaveTextContent("thin");
    expect(screen.getByText("Carrots no. 1: crop lost.")).toBeInTheDocument();
    expect(screen.getByText("1.5 beds")).toBeInTheDocument();
  });

  it("goes from a basket to the next one with the arrows", async () => {
    serve();
    await open("promise");
    const strip = screen.getByRole("toolbar");
    fireEvent.keyDown(strip, { key: "ArrowLeft" });

    expect(screen.getByRole("heading", { name: /Basket of W31/ })).toHaveTextContent("full");
    expect(within(strip).getAllByRole("button")[0]).toHaveFocus();
  });

  it("saves a correction by itself, on the revision that it read", async () => {
    const { written } = serve();
    await open("promise");
    fireEvent.click(screen.getByRole("button", { name: "Change: Carrots" }));
    const field = screen.getByLabelText("Grams per basket");
    fireEvent.change(field, { target: { value: "5" } });
    expect(field).toHaveAttribute("aria-invalid", "true");
    fireEvent.change(field, { target: { value: "300" } });

    await waitFor(() => expect(written()).toHaveLength(1));
    expect(written()[0]?.body?.revision).toBe(3);
    expect(written()[0]?.body?.plan.lines[0]?.portion).toBe(300);
    await screen.findByText("Saved");
  });

  it("offers the last version when another page changed the plan", async () => {
    const { state } = serve();
    await open("promise");
    state.refusal = [409, "changed"];
    fireEvent.click(screen.getByRole("button", { name: "Change: Carrots" }));
    fireEvent.click(screen.getByLabelText("In a tunnel"));
    fireEvent.click(await screen.findByRole("button", { name: "Show the last version" }));

    await screen.findByText("Saved");
    expect(screen.getByLabelText("In a tunnel")).not.toBeChecked();
  });
});

describe("the season", () => {
  it("shows what a loss takes from the baskets, and sows again", async () => {
    const { written } = serve();
    await open("season");

    expect(screen.getByText(/missing from the baskets of W32/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sow again" }));
    await waitFor(() => expect(written()).toHaveLength(1));
    expect(written()[0]?.body?.plan.changes[1]).toMatchObject({
      kind: "resow",
      line: "c",
      planned: "2027-07-05",
      quarters: 3,
    });
  });

  it("notes a delay on a planting", async () => {
    const { written } = serve();
    await open("beds");
    fireEvent.click(screen.getAllByRole("button", { name: /^Lettuces no. 1/ })[0] as HTMLElement);
    fireEvent.change(screen.getByLabelText("Weeks late"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Note the delay" }));

    await waitFor(() => expect(written()).toHaveLength(1));
    expect(written()[0]?.body?.plan.changes[1]).toMatchObject({
      kind: "late",
      line: "l",
      rank: 1,
      planned: "2027-05-17",
      weeks: 3,
    });
  });
});

describe("the other views", () => {
  it("tells the beds that are booked twice", async () => {
    serve();
    await open("beds");

    expect(screen.getByRole("heading", { name: "1 bed booked twice" })).toBeInTheDocument();
    expect(screen.getByText(/Lettuces no. 1 wants it from W20/)).toBeInTheDocument();
  });

  it("shows each assumption with its source, and never as a promise", async () => {
    serve();
    await open("assumptions");

    expect(screen.getByText("None of these numbers is a promise.")).toBeInTheDocument();
    expect(screen.getAllByText("Eurostat")).toHaveLength(2);
    expect(screen.getAllByText("no source").length).toBeGreaterThan(2);
  });

  it("prints no secret on the sheet", async () => {
    serve();
    await open("sheet");
    const sheets = document.querySelector(".sheets");

    expect(sheets).toHaveTextContent("Carrots no. 1");
    expect(sheets?.innerHTML).not.toContain("rebours_key_");
  });

  it("deletes the plan after a second question", async () => {
    const { state } = serve();
    await open("promise");
    fireEvent.click(screen.getByRole("button", { name: "Link, name, deletion" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete this plan" }));
    expect(state.calls.some((call) => call.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete for ever" }));

    await screen.findByRole("button", { name: "Open the example" });
    expect(state.calls.some((call) => call.method === "DELETE")).toBe(true);
  });
});
