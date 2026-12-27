// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import type { EventState, OwnState } from "../src/client";
import { answer, event, Refusal, serve, volunteer } from "./event";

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
      [`POST ${API}/event/repairs`]: answer(),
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
      [`POST ${API}/event/repairs`]: answer(),
      ...replies,
    });
    open(REGIE);
    return calls;
  }

  it("proposes the smallest change, with its reasons", async () => {
    const calls = coordinate();

    expect(await screen.findByText("2 people to tell.")).toBeVisible();
    expect(screen.getByText(/it cannot disturb fewer people/)).toBeVisible();
    expect(screen.getByText(/has the skill “adult”/)).toBeVisible();
    expect(screen.getByText(/was not expected that day · 3 h 30 min/)).toBeVisible();
    expect(calls.find((one) => one.path.endsWith("/event"))?.secret).toBe(
      "Bearer piedleve_coordinator_x",
    );
  });

  it("does not claim a proof that it does not have", async () => {
    const [proposal] = answer().proposals;
    coordinate({
      [`POST ${API}/event/repairs`]: answer({
        proposals: [{ ...proposal!, proven: false, missing: 1, under_minimum: 1 }],
      }),
    });

    expect(await screen.findByText(/A shorter one may exist/)).toBeVisible();
    expect(screen.getByText(/1 place left empty, and a post under its minimum/)).toBeVisible();
  });

  it("shows the proposal in the plan before it is applied", async () => {
    coordinate();
    await screen.findByText("2 people to tell.");

    const bar = within(screen.getByRole("region", { name: "Bar" }));
    expect(bar.getByRole("button", { name: /^Ana.*is not coming/ })).toBeVisible();
    expect(await bar.findByRole("button", { name: /^Bob.*proposed here/ })).toBeVisible();
    const door = within(screen.getByRole("region", { name: "Door" }));
    expect(door.getByRole("button", { name: /^Bob.*would go elsewhere/ })).toBeVisible();
  });

  it("applies a proposal, then says whom to tell", async () => {
    const notice = {
      id: "n1",
      volunteer_id: "bob",
      added: ["bar"],
      removed: ["door"],
      created_at: "2027-06-12T10:00+00:00",
      told_at: null,
      seen_at: null,
    };
    const calls = coordinate({
      [`POST ${API}/event/changes`]: event({ revision: 4, deserted: [], notices: [notice] }),
    });

    fireEvent.click(await screen.findByText("Apply this change"));

    expect(await screen.findByText("1 person to tell")).toBeVisible();
    const sms = screen.getByText("Text").getAttribute("href") ?? "";
    expect(sms).toMatch(/^sms:0639980002\?body=/);
    expect(decodeURIComponent(sms)).toContain("piedleve_volunteer_bob");
    expect(calls.find((one) => one.path.endsWith("/changes"))?.body).toEqual({
      revision: 3,
      changes: [
        { volunteer_id: "bob", added: ["bar"], removed: ["door"] },
        { volunteer_id: "cleo", added: ["door"], removed: [] },
      ],
    });
  });

  it("searches again without the person who says no", async () => {
    const calls = coordinate();

    fireEvent.click(await screen.findByRole("button", { name: /^Says no.*without Cléo/ }));

    expect(await screen.findByText(/^Without Cléo\./)).toBeVisible();
    await waitFor(() => {
      const asked = calls.filter((one) => one.path.endsWith("/repairs"));
      expect(asked.at(-1)?.body).toMatchObject({ excluded: ["cleo"] });
    });
  });

  it("says why nobody can come", async () => {
    coordinate({ [`POST ${API}/event/repairs`]: answer({ proposals: [] }) });

    expect(await screen.findByText(/No change covers/)).toBeVisible();
    expect(screen.getByText("2 are busy elsewhere at this time")).toBeInTheDocument();
    expect(screen.getByText("1 does not have the skill")).toBeInTheDocument();
  });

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

  it("reads the plan again when it changed meanwhile", async () => {
    const calls = coordinate({
      [`POST ${API}/event/changes`]: new Refusal(409, { code: "changed" }),
    });

    fireEvent.click(await screen.findByText("Apply this change"));

    expect(await screen.findByText(/The plan changed in the meantime/)).toBeVisible();
    expect(calls.filter((one) => one.path.endsWith("/event"))).toHaveLength(2);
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

describe("the page of a volunteer", () => {
  const shift = {
    id: "bar",
    post: "Bar",
    place: "Hall",
    starts_at: "2027-06-12T22:00",
    ends_at: "2027-06-13T02:00",
    absent: false,
  };
  const own: OwnState = {
    event: "Meadow Fair",
    contact: "06 39 98 00 00",
    name: "Cléo",
    expires_at: "2027-06-27T02:00+00:00",
    shifts: [shift],
    news: { added: ["bar"], removed: [] },
  };

  it("shows the news, and says that they were read", async () => {
    const calls = serve({
      [`GET ${API}/mine`]: own,
      [`POST ${API}/mine/seen`]: { ...own, news: null },
    });
    open("#/volunteer/piedleve_volunteer_x");

    expect(await screen.findByText("22:00 – 02:00")).toBeVisible();
    expect(screen.getByText("Saturday 12 June")).toBeVisible();
    fireEvent.click(screen.getByText("I have seen it"));

    await waitFor(() => expect(screen.queryByText("Your shifts have changed")).toBeNull());
    expect(calls.at(-1)?.secret).toBe("Bearer piedleve_volunteer_x");
  });

  it("notes an absence after a second question", async () => {
    const calls = serve({
      [`GET ${API}/mine`]: own,
      [`POST ${API}/mine/absences`]: { ...own, shifts: [{ ...shift, absent: true }] },
    });
    open("#/volunteer/piedleve_volunteer_x");

    fireEvent.click(await screen.findByText("I cannot come"));
    fireEvent.click(screen.getByText("Confirm my absence"));

    expect(await screen.findByText("Your absence is noted.")).toBeVisible();
    expect(calls.at(-1)?.body).toEqual({ shift_id: "bar" });
  });
});
