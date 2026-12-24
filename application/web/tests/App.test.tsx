// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { reference } from "./decalage/reference";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

interface Call {
  method: string;
  path: string;
  authorization?: string;
  body: string;
}
let calls: Call[];

/** Answers each path of the api, and an error to the ones that it does not know. */
function serve(changes: Record<string, unknown> = {}) {
  const bodies: Record<string, unknown> = {
    "GET /api/health": { status: "ok" },
    "GET /api/version": { version: "9.9.9" },
    "GET /api/decalage/reference": reference,
    ...changes,
  };
  vi.stubGlobal("fetch", (url: string, options: RequestInit = {}) => {
    const path = new URL(url, "http://page.test").pathname;
    const method = options.method ?? "GET";
    const authorization = (options.headers as Record<string, string>)?.Authorization;
    const text = String(options.body ?? "");
    calls.push({ method, path, authorization, body: text });
    const body = bodies[`${method} ${path}`];
    return Promise.resolve(Response.json(body ?? {}, { status: body ? 200 : 503 }));
  });
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal("scrollTo", vi.fn());
  // The canvas has no drawing here.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function openExample(name = "Open the example") {
  serve();
  render(<App config={config} />);
  fireEvent.click(screen.getByRole("button", { name }));
  await screen.findByTestId("cost-dual", undefined, { timeout: 20_000 });
}

function choose(...files: File[]) {
  fireEvent.change(screen.getByLabelText("Choose my files"), { target: { files } });
}
const week = (days = 7) => {
  const lines = ["Début;Fin;Valeur (en kW)"];
  const two = (value: number) => String(value).padStart(2, "0");
  for (let slot = 0; slot < days * 48; slot += 1) {
    const at = (one: number) =>
      `${two(12 + Math.floor(one / 48))}/01/2026 ${two(Math.floor(one / 2) % 24)}:${one % 2 ? "30" : "00"}:00`;
    lines.push(`${at(slot)};${at(slot + 1)};${slot % 48 === 38 ? "2" : "0,5"}`);
  }
  return new File([lines.join("\n")], "week.csv");
};

describe("the page", () => {
  it("shows the state of the api and the versions", async () => {
    serve();
    render(<App config={config} />);

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer, and tries again", async () => {
    serve({ "GET /api/health": undefined, "GET /api/decalage/reference": undefined });
    render(<App config={{ apiUrl: "", ssrVersion: "" }} />);

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
    expect(await screen.findByRole("alert")).toHaveTextContent("The prices could not be read");

    serve();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });
});

describe("the example", () => {
  it("shows the three tariffs, and what each habit changes", async () => {
    await openExample();

    expect(screen.getByText(/An invented home/)).toBeInTheDocument();
    for (const option of ["base", "dual", "tempo"]) {
      expect(screen.getByTestId(`cost-${option}`)).toHaveTextContent(/€\d/);
    }
    const car = screen.getByTestId("habit-car");
    expect(car).toHaveTextContent(/Found and moved on 1\d\d days/);
    expect(within(car).getByText("Heures creuses").nextSibling).toHaveTextContent(/^−€\d+/);

    fireEvent.click(within(car).getByRole("button", { name: /Remove/ }));
    expect(screen.queryByTestId("habit-car")).toBeNull();
  });

  it("sends nothing of the consumption while the page is used", async () => {
    await openExample("See the example with five files");

    expect(screen.getByText(/hid the hours of the measured days/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Subscribed power"), { target: { value: "6" } });
    expect(calls.map(({ method, path }) => `${method} ${path}`).sort()).toEqual([
      "GET /api/decalage/reference",
      "GET /api/health",
      "GET /api/version",
    ]);
  });
});

describe("the files of a user", () => {
  it("are read, and the ones that cannot be are named", async () => {
    serve();
    render(<App config={config} />);
    choose(week(), new File(["hello"], "letter.csv"));

    expect(await screen.findByText(/letter.csv: I do not recognise/)).toBeInTheDocument();
    // 47 half-hours at 0.5 kW and one at 2 kW, for 7 days.
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "89 kWh from 12 January 2026 to 18 January 2026",
    );
    expect(screen.getByText(/This is not a year/)).toBeInTheDocument();
    expect(screen.queryByTestId("habit-washing")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Washing machine or dishwasher" }));
    expect(screen.getByTestId("habit-washing")).toBeInTheDocument();
  });

  it("stay out of the page when there is nothing to read", async () => {
    serve();
    render(<App config={config} />);
    choose(new File(["hello"], "letter.csv"));

    expect(await screen.findByRole("alert")).toHaveTextContent("I do not recognise this table");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("What if the laundry");
  });

  it("need the hours, not only the days", async () => {
    serve();
    render(<App config={config} />);
    choose(new File(["Date;Valeur (en kWh)\n12/01/2026;9,5"], "days.csv"));

    expect(await screen.findByRole("alert")).toHaveTextContent("at least a week");
  });
});

it("says when the energy of the days waits for more hours", async () => {
  serve();
  render(<App config={config} />);
  choose(week(2), new File(["Date;Valeur (en kWh)\n20/01/2026;9,5"], "days.csv"));

  expect(await screen.findByText(/at least 5 complete days/)).toBeInTheDocument();
});

describe("the prices", () => {
  it("can be corrected, then published ones come back", async () => {
    await openExample();
    const before = screen.getByTestId("cost-base").textContent;

    const field = screen.getByLabelText("kWh, €");
    // As a French bill writes it.
    fireEvent.change(field, { target: { value: "0,4" } });
    fireEvent.blur(field);
    expect(screen.getByTestId("cost-base").textContent).not.toBe(before);
    expect(screen.getByText(/You changed these prices/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Back to the published prices" }));
    expect(screen.getByTestId("cost-base").textContent).toBe(before);
  });

  it("follow the power, and say when an option does not exist", async () => {
    await openExample();
    const power = screen.getByLabelText("Subscribed power");

    fireEvent.change(power, { target: { value: "18" } });
    expect(screen.getByTestId("cost-base")).toHaveTextContent("no longer offers it");
    fireEvent.change(power, { target: { value: "3" } });
    expect(screen.getByTestId("cost-tempo")).toHaveTextContent("starts at 6 kVA");
  });
});
