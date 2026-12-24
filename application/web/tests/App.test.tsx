// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { catalogue, plan } from "./answers";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };
const SECRET = "s".repeat(43);

type Answer = { status?: number; body?: unknown };

const running: Record<string, Answer> = {
  "GET /api/health": { body: { status: "ok" } },
  "GET /api/version": { body: { version: "9.9.9" } },
  "GET /api/escales/catalogue": { body: catalogue },
  "POST /api/escales/plan": { body: plan },
  "POST /api/escales/stacks": {
    status: 201,
    body: { secret: SECRET, kept_until: "2027-06-22T00:00:00Z" },
  },
  "DELETE /api/escales/stack": { status: 204 },
};

/** Answers each request, or fails with a 503 when there is no answer for it. */
function serve(answers: Record<string, Answer> = {}) {
  const fetchMock = vi.fn((url: string, init: RequestInit = {}) => {
    const path = `${init.method ?? "GET"} ${new URL(url).pathname}`;
    const { status = 200, body } = { ...running, ...answers }[path] ?? { status: 503, body: {} };
    return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const FILE = `services:
  secret-project:
    image: nextcloud:31.0.2-apache
    container_name: hidden-container
    environment:
      ADMIN_PASSWORD: hunter2
    volumes:
      - /home/somebody/files:/data
  photos:
    image: ghcr.io/immich-app/immich-server:v2.7.5
  cache:
    image: redis:7
  internal:
    image: registry.company.test/internal-tool:1.0
`;

async function readFile(text = FILE) {
  const user = userEvent.setup();
  render(<App config={config} />);
  await user.click(await screen.findByLabelText(/Your Compose file/));
  await user.paste(text);
  await user.click(screen.getByRole("button", { name: "Read the file" }));
  return user;
}

async function trace() {
  const user = await readFile();
  await user.click(screen.getByRole("button", { name: "Trace the route" }));
  await screen.findByRole("heading", { name: "Your route" });
  return user;
}

async function violations() {
  // The contrast needs a real browser.
  const { violations } = await axe.run(document, {
    rules: { "color-contrast": { enabled: false } },
  });
  return violations.map(({ id, nodes }) => [id, nodes.map(({ html }) => html)]);
}

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/");
});
afterEach(() => vi.unstubAllGlobals());

describe("the state of the service", () => {
  it("shows the health and the versions", async () => {
    serve();
    render(<App config={config} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("healthy"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer", async () => {
    serve({ "GET /api/health": { status: 503 }, "GET /api/version": { status: 503 } });
    render(<App config={config} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
  });

  it("does not call an api healthy when it says that it is not", async () => {
    serve({ "GET /api/health": { body: { status: "failing" } } });
    render(<App config={config} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
  });

  it("names a page without a server that rendered it", async () => {
    serve();
    render(<App config={{ ...config, ssrVersion: "" }} />);

    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
    await screen.findByLabelText(/Your Compose file/);
  });
});

describe("the Compose file", () => {
  it("never leaves the page", async () => {
    const fetchMock = serve();
    const user = await readFile();
    const before = fetchMock.mock.calls.length;
    expect(screen.getByText("registry.company.test/internal-tool:1.0")).toBeInTheDocument();
    const shown: unknown = JSON.parse(screen.getByTestId("sent").textContent);

    await user.click(screen.getByRole("button", { name: "Trace the route" }));
    await user.click(await screen.findByRole("button", { name: "Create a secret link" }));
    await screen.findByRole("heading", { name: "Your secret link" });

    // Reading the file asked for nothing, and the page showed exactly what it sent then.
    const [planned, saved] = fetchMock.mock.calls.slice(before);
    expect(fetchMock.mock.calls).toHaveLength(before + 2);
    expect(JSON.parse(planned[1]?.body as string)).toEqual(shown);
    expect(shown).toEqual({
      services: [
        { image: "docker.io/library/nextcloud", tag: "31.0.2-apache" },
        { image: "ghcr.io/immich-app/immich-server", tag: "v2.7.5" },
        { image: "docker.io/library/redis", tag: "7" },
      ],
    });
    expect(JSON.parse(saved[1]?.body as string)).toEqual({ ...(shown as object), done: [] });
    const everything = JSON.stringify(fetchMock.mock.calls);
    for (const word of ["hunter2", "ADMIN", "secret-project", "hidden", "somebody", "company"]) {
      expect(everything).not.toContain(word);
    }
    expect(JSON.stringify({ ...localStorage })).not.toContain("hunter2");
  });

  it("says what is wrong with it", async () => {
    serve();
    await readFile("services:\n  a: 1\n  a: 2\n");

    expect(screen.getByRole("alert")).toHaveTextContent("not valid YAML. Look at line 3.");
  });

  it("says when nothing is covered, without a request", async () => {
    const fetchMock = serve();
    await readFile("services:\n  a:\n    image: x.test/a:1\n");

    expect(screen.getByRole("heading", { name: /No image of this file/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Trace the route" })).toBeNull();
    expect(JSON.stringify(fetchMock.mock.calls)).not.toContain("/plan");
  });

  it("asks for a version that the tag does not say", async () => {
    const alone = { services: [{ ...plan.services[0], status: "up-to-date" }], steps: [] };
    const fetchMock = serve({ "POST /api/escales/plan": { body: alone } });
    const user = await readFile("services:\n  a:\n    image: nextcloud\n");
    const field = screen.getByLabelText("Current version");

    await user.type(field, "latest");
    expect(field).toBeInvalid();
    expect(screen.getByRole("button", { name: "Trace the route" })).toBeDisabled();
    await user.clear(field);
    await user.type(field, "31.0.2");
    await user.click(screen.getByRole("button", { name: "Trace the route" }));

    expect(await screen.findByText(/Nothing to do/)).toBeInTheDocument();
    const body = fetchMock.mock.calls.at(-1)?.[1]?.body as string;
    expect(JSON.parse(body)).toEqual({
      services: [{ image: "docker.io/library/nextcloud", tag: "latest", version: "31.0.2" }],
    });
  });

  it("labels the example as one", async () => {
    serve();
    const user = userEvent.setup();
    render(<App config={config} />);

    await user.click(await screen.findByRole("button", { name: "Try with an example" }));

    expect(screen.getByText(/This is an example/)).toBeInTheDocument();
  });
});

describe("the route", () => {
  it("shows every step with its backup and its source", async () => {
    serve();
    await trace();

    for (const step of plan.steps) {
      const heading = screen.getByRole("heading", {
        name: new RegExp(`${step.start} → ${step.to}`),
      });
      const port = within(heading.closest("li")!);
      expect(port.getByRole("checkbox", { name: /Back up/ })).not.toBeChecked();
      expect(port.getByText(step.backup.quote)).toBeInTheDocument();
    }
    expect(screen.getByText(/have no rules for its upgrades yet/)).toBeInTheDocument();
    for (const link of screen.getAllByRole("link")) {
      expect(link).toHaveAttribute("rel", "noreferrer");
    }
  });

  it("does not say that there is nothing to do when it does not know", async () => {
    const services = plan.services.map((service) => ({ ...service, status: "too-old" }));
    serve({ "POST /api/escales/plan": { body: { services, steps: [] } } });
    await trace();

    expect(screen.getByText(/does not mean that there is nothing to do/)).toBeInTheDocument();
    expect(screen.queryByText(/^Nothing to do/)).toBeNull();
  });

  it("counts what is done", async () => {
    serve();
    const user = await trace();

    await user.click(screen.getAllByRole("checkbox")[0]);

    expect(screen.getByText(/1 of \d+ tasks done/)).toBeInTheDocument();
  });

  it("says when there are too many requests, and keeps the file", async () => {
    serve({ "POST /api/escales/plan": { status: 429 } });
    const user = await readFile();
    await user.click(screen.getByRole("button", { name: "Trace the route" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests");
    expect(screen.getByRole("button", { name: "Trace the route" })).toBeEnabled();
  });
});

describe("a saved route", () => {
  const stack = {
    services: [
      { image: "docker.io/library/nextcloud", tag: "31.0.2-apache" },
      { image: "ghcr.io/immich-app/immich-server", tag: "v2.7.5" },
      { image: "docker.io/library/redis", tag: "7" },
    ],
    done: [`${plan.steps[0].id}/backup`],
    kept_until: "2027-06-22T00:00:00Z",
  };
  const saved = {
    "GET /api/escales/stack": { body: stack },
    "PUT /api/escales/stack": { body: stack },
  };

  async function open(answers: Record<string, Answer> = saved) {
    const fetchMock = serve(answers);
    window.history.replaceState(null, "", `/#/s/${SECRET}`);
    render(<App config={config} />);
    return fetchMock;
  }

  it("opens with its secret in a header, never in an address", async () => {
    const fetchMock = await open();

    await screen.findByRole("heading", { name: "Your route" });
    expect(screen.getAllByRole("checkbox")[0]).toBeChecked();
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith("/stack"));
    expect(call?.[1]?.headers).toEqual({ Authorization: `Bearer ${SECRET}` });
    for (const [url] of fetchMock.mock.calls) {
      expect(url).not.toContain(SECRET);
    }
  });

  it("saves what is ticked", async () => {
    const fetchMock = await open();
    const user = userEvent.setup();
    await screen.findByRole("heading", { name: "Your route" });

    await user.click(screen.getAllByRole("checkbox")[1]);

    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    const put = fetchMock.mock.calls.filter(([, init]) => init?.method === "PUT");
    expect(put).toHaveLength(1);
    const { done } = JSON.parse(put[0][1]?.body as string) as { done: string[] };
    expect(done).toHaveLength(2);
  });

  it("says when a tick is not saved", async () => {
    await open({ ...saved, "PUT /api/escales/stack": { status: 503 } });
    const user = userEvent.setup();
    await screen.findByRole("heading", { name: "Your route" });

    await user.click(screen.getAllByRole("checkbox")[1]);

    expect(await screen.findByText("Not saved.")).toBeInTheDocument();
  });

  it("is deleted after a second question", async () => {
    const fetchMock = await open();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Yes, delete" }));

    expect(await screen.findByText(/deleted from our database/)).toBeInTheDocument();
    expect(window.location.hash).toBe("");
  });

  it("says when it is gone", async () => {
    await open({ "GET /api/escales/stack": { status: 404 } });

    expect(await screen.findByRole("alert")).toHaveTextContent("There is no such stack");
    expect(screen.getByRole("button", { name: "New route" })).toBeInTheDocument();
  });
});

describe("the page", () => {
  it("can be loaded again when the api was away", async () => {
    const away = serve({ "GET /api/escales/catalogue": { status: 502 } });
    const user = userEvent.setup();
    render(<App config={config} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The server does not answer");
    expect(away).toHaveBeenCalled();

    serve();
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByLabelText(/Your Compose file/)).toBeInTheDocument();
  });

  it("is accessible on its three screens", async () => {
    serve();
    document.title = "Escales";
    document.documentElement.lang = "en";
    const user = userEvent.setup();
    render(<App config={config} />);
    await user.click(await screen.findByLabelText(/Your Compose file/));
    expect(await violations()).toEqual([]);
    await user.paste(FILE);
    await user.click(screen.getByRole("button", { name: "Read the file" }));
    expect(await violations()).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Trace the route" }));
    await screen.findByRole("heading", { name: "Your route" });
    expect(await violations()).toEqual([]);
  }, 20_000);
});
