// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import type { EventState } from "../src/client";
import { event, Refusal, serve, volunteer } from "./event";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };
const API = "/api/pied-leve";
const REGIE = "#/coordinator/piedleve_coordinator_x";

function open(hash: string) {
  location.hash = hash;
  render(<App config={config} />);
}

beforeEach(() => {
  // jsdom has no window over the page, and no scroll.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  vi.stubGlobal("scrollTo", vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
  location.hash = "";
});

describe("the state of the services", () => {
  it("shows the health and the versions", async () => {
    serve({});
    open("");

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer", async () => {
    serve({ "GET /api/health": new Refusal(503, "") });
    open("");

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
  });

  it("does not call an api healthy when it says that it is not", async () => {
    serve({ "GET /api/health": { status: "failing" } });
    open("");

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
  });
});

describe("the first page", () => {
  it("opens the example in one click", async () => {
    serve({
      [`POST ${API}/examples`]: { secret: "piedleve_coordinator_x" },
      [`GET ${API}/event`]: event(),
    });
    open("");

    fireEvent.click(screen.getByText("Open the example"));

    expect(await screen.findByText("Meadow Fair")).toBeVisible();
    expect(location.hash).toBe(REGIE);
  });

  it("sends both sheets, and tells which lines are wrong", async () => {
    const problems = [{ sheet: "shifts", line: 4, code: "bad_time", value: "tomorrow" }];
    const calls = serve({ [`POST ${API}/events`]: new Refusal(422, { code: "sheets", problems }) });
    open("");

    fireEvent.click(screen.getByText("Fill in a sample"));
    fireEvent.change(screen.getByLabelText("Name of the event"), {
      target: { value: "Tournament" },
    });
    fireEvent.click(screen.getByText("Open my plan"));

    expect(await screen.findByText(/^Shifts, line 4: “tomorrow”/)).toBeVisible();
    const body = calls.find((one) => one.method === "POST")?.body;
    expect(body).toMatchObject({ name: "Tournament", pause: 30, rest: 540, day_limit: 480 });
  });
});

describe("the page of the coordinator", () => {
  function coordinate(replies: Record<string, unknown> = {}, state: EventState = event()) {
    const calls = serve({
      [`GET ${API}/event`]: state,
      ...replies,
    });
    open(REGIE);
    return calls;
  }

  it("notes an absence for the day that is shown", async () => {
    const calls = coordinate({ [`POST ${API}/event/absences`]: event({ revision: 4 }) });

    fireEvent.change(await screen.findByLabelText("Name of the absent person"), {
      target: { value: "Bob" },
    });
    fireEvent.click(screen.getByText("Note the absence"));

    await waitFor(() =>
      expect(calls.find((one) => one.path.endsWith("/absences"))?.body).toEqual({
        volunteer_id: "bob",
        starts_at: "2027-06-12T06:00",
        ends_at: "2027-06-13T06:00",
      }),
    );
  });

  it("opens somebody, and notes that they come after all", async () => {
    const calls = coordinate({
      [`DELETE ${API}/event/absences/away`]: event({ revision: 4, deserted: [] }),
    });

    fireEvent.click(await screen.findByRole("button", { name: /^Ana.*is not coming/ }));
    fireEvent.click(await screen.findByText("Coming after all"));

    await waitFor(() => expect(calls.some((one) => one.method === "DELETE")).toBe(true));
  });

  it("deletes the event after a second question", async () => {
    const calls = coordinate({ [`DELETE ${API}/event`]: null });

    fireEvent.click(await screen.findByText("Settings"));
    fireEvent.click(screen.getByText("Delete the event"));
    expect(calls.some((one) => one.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByText("Yes, delete everything"));

    expect(await screen.findByText("Open the example")).toBeVisible();
  });

  it("finds a volunteer without the accents", async () => {
    coordinate({}, event({ volunteers: [volunteer("Zoé"), volunteer("Bob")] }));

    fireEvent.click(await screen.findByText("Volunteers"));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zoe" } });

    expect(screen.getByRole("button", { name: "Zoé" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Bob" })).toBeNull();
  });

  it("explains a link that opens nothing", async () => {
    serve({ [`GET ${API}/event`]: new Refusal(401, { code: "unknown_link" }) });
    open(REGIE);

    expect(await screen.findByRole("alert")).toHaveTextContent("This link opens nothing");
  });
});
