// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { link } from "../src/route";
import { full, KEY, OTHER, PRODUCT, running, serve, space, summary, VERSION, version } from "./api";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

function open(hash: string) {
  window.location.hash = hash;
  return render(<App config={config} />);
}

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));

afterEach(() => vi.unstubAllGlobals());

describe("The page", () => {
  it("tells the state and the versions of the services", async () => {
    serve(running);
    open("");

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer, or is not well", async () => {
    serve({});
    const { unmount } = open("");
    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
    unmount();

    serve({ ...running, "GET /api/health": { status: "failing" } });
    open("");
    await screen.findByText("9.9.9");
    expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable");
  });

  it.each([
    ["home", "#/"],
    ["sources", "#/sources"],
    ["space", link(KEY)],
    ["send", link(KEY, "send")],
    ["product", link(KEY, "product", PRODUCT)],
    ["version", link(KEY, "version", VERSION)],
    ["report", link(KEY, "report", VERSION)],
  ])("has no accessibility fault that axe sees: %s", async (_, hash) => {
    serve(full);
    const { container } = open(hash);
    await screen.findByRole("heading", { level: 1 });

    // jsdom draws nothing: the contrasts are not checked here.
    const { violations } = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(violations.map(({ id, nodes }) => [id, nodes[0]?.html])).toEqual([]);
  });
});

describe("The home", () => {
  it("opens a space, and asks to keep its link", async () => {
    const calls = serve({ ...full, "POST /api/sillage/spaces": { key: KEY } });
    open("");

    fireEvent.change(screen.getByLabelText("Name of the space"), { target: { value: "Workshop" } });
    fireEvent.click(screen.getByRole("button", { name: "Open the space" }));

    const address = await screen.findByDisplayValue(new RegExp(`${KEY}$`));
    expect(address).toBeVisible();
    expect(calls.find((call) => call.method === "POST")?.body).toEqual({ name: "Workshop" });
  });

  it("refuses what is not a link, and opens one that is", async () => {
    serve(full);
    open("");
    const field = screen.getByLabelText("Paste it here");

    fireEvent.change(field, { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(screen.getByRole("alert")).toBeVisible();

    fireEvent.change(field, { target: { value: `https://page.test/${link(KEY)}` } });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(await screen.findByRole("heading", { name: "Kiosk" })).toBeVisible();
  });
});

describe("The space", () => {
  it("says first what changed, and for which versions", async () => {
    const calls = serve(full);
    open(link(KEY));

    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Since yesterday");
    const log = screen.getByText("CVE-2026-0001").closest("li")!;
    expect(within(log).getByRole("link", { name: /Kiosk 2.0/ })).toHaveAttribute(
      "href",
      link(KEY, "version", VERSION),
    );
    expect(calls.find((call) => call.path === "/api/sillage/space")?.authorization).toBe(
      `Bearer ${KEY}`,
    );
    expect(calls.some((call) => call.path.includes(KEY))).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "7 days" }));
    await waitFor(() =>
      expect(calls.some((call) => call.path === "/api/sillage/changes?days=7")).toBe(true),
    );
  });

  it("does not call a version clear before it is checked", async () => {
    const waiting = summary({
      waiting: true,
      asked: true,
      checked_at: null,
      found: 0,
      open: {},
      months: [],
    });
    serve({ ...full, "GET /api/sillage/space": space([waiting]), "GET /api/sillage/changes": [] });
    open(link(KEY));

    expect(await screen.findByText(/Waiting for the first check/)).toBeVisible();
    expect(screen.queryByText("No known open vulnerability")).toBeNull();
  });

  it("says when osv does not answer", async () => {
    const osv = { answered_at: null, outage_at: "2026-12-24T01:00:00Z" };
    serve({ ...full, "GET /api/sillage/space": { ...space(), osv } });
    open(link(KEY));

    expect(await screen.findByText(/OSV did not answer/)).toBeVisible();
  });

  it("offers a first step when it is empty", async () => {
    serve({
      ...full,
      "GET /api/sillage/space": { ...space(), products: [] },
      "GET /api/sillage/changes": [],
    });
    open(link(KEY));

    expect(await screen.findByRole("link", { name: "Send a version" })).toHaveAttribute(
      "href",
      link(KEY, "send"),
    );
  });

  it("asks again before it deletes everything", async () => {
    const calls = serve({ ...full, "DELETE /api/sillage/space": { status: 204 } });
    open(link(KEY));

    fireEvent.click(await screen.findByRole("button", { name: "Delete the space" }));
    expect(calls.some((call) => call.method === "DELETE")).toBe(false);
    const question = screen.getByRole("alertdialog");
    fireEvent.click(within(question).getByRole("button", { name: "Delete the space" }));
    await waitFor(() => expect(window.location.hash).toBe("#/"));
    expect(calls.some((call) => call.method === "DELETE")).toBe(true);
  });

  it("explains an unknown link and an api that is away", async () => {
    const refused = { status: 401, body: { detail: { code: "unknown_link", message: "" } } };
    serve({ ...running, "GET /api/sillage/space": refused, "GET /api/sillage/changes": refused });
    const { unmount } = open(link(KEY));
    expect(await screen.findByRole("alert")).toHaveTextContent(/link/);
    unmount();

    serve(running);
    open(link(KEY));
    expect(await screen.findByRole("button", { name: "Try again" })).toBeVisible();
  });
});

describe("A version", () => {
  it("shows the text of an advisory as text", async () => {
    serve(full);
    open(link(KEY, "version", VERSION));

    expect(await screen.findByText("A <b>loop</b> without an end")).toBeVisible();
  });

  it("writes one decision for a component, for several versions", async () => {
    const calls = serve({ ...full, "POST /api/sillage/decisions": { decisions: 4 } });
    open(link(KEY, "version", VERSION));

    fireEvent.click(await screen.findByRole("button", { name: /Decide for all 2/ }));
    fireEvent.click(screen.getByLabelText("It is fixed in a later version"));
    fireEvent.change(screen.getByLabelText("Version that fixes it"), { target: { value: "2.1" } });
    fireEvent.click(screen.getByLabelText("1.0"));
    fireEvent.click(screen.getByRole("button", { name: "Write in the log" }));

    await waitFor(() => expect(calls.some((call) => call.method === "POST")).toBe(true));
    expect(calls.find((call) => call.method === "POST")?.body).toEqual({
      versions: [VERSION, OTHER],
      vulnerabilities: ["CVE-2026-0001", "CVE-2026-0002"],
      status: "fixed",
      justification: "",
      detail: "",
      fixed_in: "2.1",
      author: "",
    });
    expect(await screen.findByText(/4 decisions written in the log/)).toBeVisible();
  });

  it("filters the ones that have an answer, with their log", async () => {
    serve(full);
    open(link(KEY, "version", VERSION));

    fireEvent.click(await screen.findByRole("button", { name: "Answered 1" }));
    expect(screen.getByText("CVE-2026-0003")).toBeVisible();
    expect(screen.queryByText("CVE-2026-0001")).toBeNull();
    expect(screen.getByText(/in 2\.1/)).toBeInTheDocument();
  });
});

describe("The report", () => {
  it("tells its limits, its sources and what was not compared", async () => {
    serve(full);
    open(link(KEY, "report", VERSION));

    expect(await screen.findByRole("table")).toBeVisible();
    expect(
      screen.getByText(/3 published vulnerabilities .* 1 without a final position/),
    ).toBeVisible();
    expect(screen.getByText(/nor a statement of compliance/)).toBeVisible();
    expect(screen.getByText(/GitHub Advisory Database \(CC-BY-4.0\)/)).toBeVisible();
    expect(screen.getByText("1 marked as private, never sent")).toBeVisible();
    expect(screen.getAllByText("No position yet.")).toHaveLength(2);
  });

  it("does not say that nothing was found before a check", async () => {
    serve({
      ...full,
      [`GET /api/sillage/versions/${VERSION}`]: version({
        checked_at: null,
        waiting: true,
        findings: [],
      }),
    });
    open(link(KEY, "report", VERSION));

    expect(await screen.findByText(/Waiting for the first check/)).toBeVisible();
  });
});

describe("The sending of a version", () => {
  const fill = async (size: number) => {
    const file = new File(["{}"], "sbom.json", { type: "application/json" });
    Object.defineProperty(file, "size", { value: size });
    fireEvent.change(await screen.findByLabelText("Version"), { target: { value: "2.4" } });
    fireEvent.change(screen.getByLabelText("SBOM file"), { target: { files: [file] } });
    fireEvent.submit(screen.getByRole("button", { name: "Send" }).closest("form")!);
    return file;
  };

  it("sends the file as it is, then shows the version", async () => {
    const path = `/api/sillage/products/${PRODUCT}/versions/2.4`;
    const calls = serve({ ...full, [`PUT ${path}`]: { id: VERSION } });
    open(link(KEY, "send", PRODUCT));

    const file = await fill(2);
    await waitFor(() => expect(window.location.hash).toBe(link(KEY, "version", VERSION)));
    expect(calls.find((call) => call.method === "PUT")?.body).toBe(file);
  });

  it("explains why a file is refused, and sends nothing that is too large", async () => {
    const calls = serve({
      ...full,
      [`PUT /api/sillage/products/${PRODUCT}/versions/2.4`]: {
        status: 422,
        body: { detail: { code: "unknown_format", message: "" } },
      },
    });
    open(link(KEY, "send", PRODUCT));
    await fill(2);
    expect(await screen.findByRole("alert")).toHaveTextContent(/CycloneDX/);

    const before = calls.length;
    await fill(6 * 1024 * 1024);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/5 MB/));
    expect(calls).toHaveLength(before);
  });
});

describe("The tokens", () => {
  it("shows a new token once, with an example that does not hold it", async () => {
    const token = "sillage_push_" + "p".repeat(43);
    serve({ ...full, [`POST /api/sillage/products/${PRODUCT}/tokens`]: { token } });
    open(link(KEY, "product", PRODUCT));

    fireEvent.click(await screen.findByRole("button", { name: "Create a token" }));
    expect(await screen.findByDisplayValue(token)).toBeVisible();
    const example = screen.getByRole("region", { name: "Example for GitHub Actions" });
    expect(example).toHaveTextContent("http://api.test/api/sillage/push/${VERSION#v}");
    expect(example).not.toHaveTextContent(token);
  });
});
