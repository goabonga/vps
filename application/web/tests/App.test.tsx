// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import type { Event, Summary, Tag } from "../src/greffier/api";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };
const [OLD, NEW] = ["a".repeat(40), "b".repeat(40)];
const AT = "2026-01-02T03:00:00Z";

const summary: Summary = {
  log: { name: "test/log", size: 1234, at: AT, key: "test/log+00000000+AAAA", temporary: false },
  last_round: { position: 1233, started: AT, ended: AT, read: 2, failed: [], tags: 30 },
  first_round_at: "2026-01-01T00:00:00Z",
  actions: 2,
  tags: 30,
  movements: { exact: 1, floating: 0, other: 0 },
};
const moved: Event = {
  position: 42,
  event: "moved",
  action: "a/scan",
  tag: "v0.28.0",
  kind: "exact",
  before: OLD,
  after: NEW,
  at: AT,
  previous_read_at: "2026-01-02T02:00:00Z",
};
const tag: Tag = {
  name: "v0.28.0",
  kind: "exact",
  commit: NEW,
  first_seen_at: "2026-01-01T00:00:00Z",
  changed_at: AT,
  position: 42,
  movements: 1,
};
const action = {
  ...{ name: "a/scan", followed: true, last_read_at: AT, failure: "", tags: 1 },
  ...{ exact_movements: 1, floating_movements: 0, last_movement_at: AT },
};
const lookup = {
  action: "a/scan",
  tag,
  similar: null,
  versions: ["v0.28.0"],
  commit_tags: [],
  events: [moved],
};

const BODIES: Record<string, unknown> = {
  "/api/health": { status: "ok" },
  "/api/version": { version: "9.9.9" },
  "/api/greffier": summary,
  "/api/greffier/movements": [moved],
  "/api/greffier/actions": [action, { ...action, name: "b/other", exact_movements: 0 }],
  "/api/greffier/actions/a/scan": { ...action, first_read_at: AT },
  "/api/greffier/actions/a/scan/tags": { total: 1, tags: [tag] },
  "/api/greffier/actions/a/scan/history": [moved],
  "/api/greffier/actions/a/scan/lookup": lookup,
  "/api/greffier/actions/a/scan/at": {
    status: "between",
    commit: OLD,
    event: moved,
    next_event: null,
  },
  "/api/greffier/rounds": [summary.last_round],
};

/** Answers each path of the api with a body, or with an error when it has none. */
function serve(bodies: Record<string, unknown> = {}) {
  const all = { ...BODIES, ...bodies };
  const fetchMock = vi.fn((url: string) => {
    const body = all[new URL(url).pathname];
    if (body instanceof Error) {
      return Promise.reject(body);
    }
    const status = typeof body === "number" ? body : body ? 200 : 404;
    return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function open(hash: string) {
  window.location.hash = hash;
  render(<App config={config} />);
  await waitFor(() => expect(screen.getByTestId("api-version")).not.toHaveTextContent("…"));
}

beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-01-02T03:30:00Z"));
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("App", () => {
  it("shows the exact versions that moved", async () => {
    const fetchMock = serve();
    await open("");

    const list = await screen.findByRole("list", { name: "Last movements" });
    expect(within(list).getByText("moved")).toHaveClass("alarming");
    expect(list).toHaveTextContent("between 2 Jan 2026, 02:00 UTC and 2 Jan 2026, 03:00 UTC");
    expect(within(list).getByRole("link", { name: "Entry 42" })).toHaveAttribute(
      "href",
      "http://api.test/api/greffier/log/entries/42",
    );
    expect(screen.queryByRole("alert", { name: /./ })).toBeNull();
    expect(fetchMock.mock.calls.map(([url]) => url)).toContain(
      "http://api.test/api/greffier/movements?kind=exact&count=100",
    );
  });

  it("puts together the tags that moved at the same time", async () => {
    const names = ["v0.28.0", "v0.27.0", "v0.26.0"];
    const together = names.map((name, index) => ({ ...moved, tag: name, position: 42 - index }));
    const alone = { ...moved, tag: "v9.0.0", at: "2026-01-01T09:00:00Z", position: 7 };
    serve({ "/api/greffier/movements": [...together, alone] });
    await open("");

    const list = await screen.findByRole("list", { name: "Last movements" });
    expect(within(list).getByText("3 tags")).toBeVisible();
    expect(list).toHaveTextContent("all to the same commit bbbbbbbbbb");
    expect(within(list).getByRole("link", { name: "v0.26.0", hidden: true })).toHaveAttribute(
      "href",
      "#/actions/a/scan?tag=v0.26.0",
    );
    expect(within(list).getByRole("link", { name: "Entry 7" })).toBeVisible();
  });

  it("says when what it shows must not be believed", async () => {
    const log = { ...summary.log, name: "greffier.invalid/demonstration", temporary: true };
    const last_round = { ...summary.last_round, ended: "2026-01-01T00:00:00Z" };
    serve({ "/api/greffier": { ...summary, log, last_round } });
    await open("");

    expect(await screen.findByText(/Demonstration data/)).toBeVisible();
    expect(screen.getByText(/temporary key/)).toBeVisible();
    expect(screen.getByText(/The last reading was on 1 Jan 2026/)).toBeVisible();
  });

  it("says that the register is empty", async () => {
    serve({
      "/api/greffier": {
        ...summary,
        log: null,
        last_round: null,
        first_round_at: null,
        actions: 0,
      },
    });
    await open("");

    expect(await screen.findByText(/The register is empty/)).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Last movements" })).toBeNull();
  });

  it("checks a workflow, and does not pin a version that moved", async () => {
    serve();
    await open("");
    fireEvent.change(screen.getByLabelText("Paste a workflow file"), {
      target: { value: "steps:\n  - uses: a/scan@v0.28.0\n  - uses: my/secret@v1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    const title = await screen.findByRole("heading", { name: "2 actions in this file" });
    await waitFor(() => expect(title).toHaveFocus());
    expect(screen.getByText("Moved")).toHaveClass("alarming");
    expect(screen.getByText("Not followed")).toBeVisible();
    expect(screen.queryByText("Write this instead")).toBeNull();
    expect(screen.queryByText("Pinned file")).toBeNull();
  });

  it("gives the file with the commits", async () => {
    const floating = { ...tag, name: "v0", kind: "floating" };
    serve({ "/api/greffier/actions/a/scan/lookup": { ...lookup, tag: floating } });
    await open("");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "- uses: a/scan@v0" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByText(`- uses: a/scan@${NEW} # v0.28.0`)).toBeInTheDocument();
  });

  it("tells the tag that replaced a missing one", async () => {
    serve({ "/api/greffier/actions/a/scan/lookup": { ...lookup, tag: null, similar: "v0.28.0" } });
    await open("");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "- uses: a/scan@0.28.0" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByText(/The tag v0.28.0 does/)).toBeVisible();
  });

  it("says when a text is not a workflow", async () => {
    serve();
    await open("");
    fireEvent.click(screen.getByRole("button", { name: "Check" }));

    expect(screen.getByRole("alert")).toHaveTextContent("There is no “uses:” line");
    expect(screen.getByRole("textbox")).toHaveAccessibleDescription(/There is no/);
  });

  it("finds an action", async () => {
    serve();
    await open("#/actions");
    await screen.findByRole("link", { name: "b/other" });
    fireEvent.change(screen.getByLabelText("Find an action"), { target: { value: "SCAN" } });

    expect(screen.queryByRole("link", { name: "b/other" })).toBeNull();
    expect(screen.getByRole("link", { name: "a/scan" })).toHaveAttribute(
      "href",
      "#/actions/a/scan",
    );
    fireEvent.change(screen.getByLabelText("Find an action"), {
      target: { value: "nothing" },
    });
    expect(screen.getByRole("status")).toHaveTextContent("No followed action holds “nothing”");
  });

  it("says what a tag pointed to at a date", async () => {
    const fetchMock = serve();
    await open("#/actions/a/scan?tag=v0.28.0");
    const date = await screen.findByLabelText("Date and time (UTC)");
    expect(date).toHaveValue("2026-01-02T03:00");
    fireEvent.change(date, { target: { value: "2026-01-02T02:30" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByText(/changed around this date/)).toHaveTextContent(OLD);
    const asked = fetchMock.mock.calls
      .map(([url]) => new URL(url))
      .find((url) => url.pathname.endsWith("/at"));
    expect(asked?.searchParams.get("date")).toBe("2026-01-02T02:30:00Z");
  });

  it("opens the history of the tag of the address", async () => {
    serve();
    await open("#/actions/a/scan?tag=v0.28.0");

    expect(await screen.findByRole("list", { name: "History of v0.28.0" })).toBeVisible();
    const button = screen.getByRole("button", { name: "History of v0.28.0" });
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "false");
  });

  it("says that an action is not followed", async () => {
    serve();
    await open("#/actions/no/body");

    expect(await screen.findByText("Greffier does not follow this action.")).toBeVisible();
  });

  it("shows how to check the register", async () => {
    serve();
    await open("#/register");

    expect(await screen.findByText(/uv run verify.py/)).toHaveTextContent(
      "--key 'test/log+00000000+AAAA' \\ --from http://api.test/api/greffier/log",
    );
    expect(await screen.findByText(/2 actions read, 30 tags/)).toBeVisible();
  });

  it("moves to the title of a new screen", async () => {
    serve();
    await open("");
    await act(async () => {
      window.location.hash = "#/register";
      await Promise.resolve();
    });

    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("The register"),
    );
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
    expect(document.title).toBe("The register · Greffier");
  });

  it("offers to try again when the register does not answer", async () => {
    serve({ "/api/greffier/rounds": new TypeError("no network") });
    await open("#/register");
    expect(await screen.findByText(/The register does not answer/)).toBeVisible();

    serve();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/2 actions read/)).toBeVisible();
  });

  it("says that the api runs", async () => {
    serve();
    await open("");

    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("api-health")).toHaveTextContent("healthy");
  });

  it("shows the versions of what serves it", async () => {
    serve({ "/api/health": 503 });
    await open("");

    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
    expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable");
  });
});
