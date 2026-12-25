// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../src/App";
import type { Api, Content, Fields, ReportLine } from "../src/client";

const ID = "0b7c3f2e-0000-4000-8000-000000000000";
const KEY = `accroc_link_${"k".repeat(43)}`;

const line: ReportLine = {
  id: 7,
  verdict: "breaks",
  breaks: 1,
  checks: 0,
  old_version: "1",
  new_version: "2",
  created_at: "2026-12-24T10:00:00+00:00",
};

const content: Content = {
  verdict: "breaks",
  old: { title: "Shop", version: "1" },
  new: { title: "Shop", version: "2" },
  counts: { breaks: 1, check: 0, ignored: 30, added: 1, removed: 0, changed: 2, uses: 1 },
  partial: false,
  breaks: [
    {
      code: "null",
      direction: "read",
      sentence: "`customer` may now be null.",
      advice: "Handle this case.",
      reason: "",
      before: "never null",
      after: "may be null",
      where: [{ operation: "GET /orders", field: "customer", touches: ["customer.email"] }],
      places: 3,
    },
  ],
  check: [],
  ignored: [],
  others: { added: ["GET /new"], removed: [], changed: ["GET /a", "GET /b"] },
  reasons: {},
  threads: [
    ["GET /orders", "breaks", "used"],
    ["GET /a", "changed", ""],
  ],
};

const reference = { title: "Shop", version: "1", operations: 2, received_at: line.created_at };
const used = { method: "get", path: "/orders", sends: [], reads: ["200/customer"], values: {} };
const api: Api = {
  id: ID,
  name: "Shop",
  reference,
  candidate: { ...reference, version: "2" },
  uses: [used],
  reports: [line],
  has_token: false,
};

const fields: Fields = {
  sends: [{ address: "query/page", type: "number", required: false }],
  reads: [
    { address: "200", type: "object", required: true },
    { address: "200/customer", type: "object", required: true },
    { address: "200/customer/email", type: "text", required: true },
    { address: "200/total", type: "number", required: true },
  ],
  partial: false,
};

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer>;
let calls: { route: string; body: unknown; link: string | undefined }[];

beforeEach(() => {
  calls = [];
  answers = {
    "GET /api/health": [200, { status: "ok" }],
    "GET /api/version": [200, { version: "9" }],
    "POST /api/accroc/demo": [201, { key: KEY, api: ID }],
    [`GET /api/accroc/apis/${ID}`]: [200, api],
    [`GET /api/accroc/apis/${ID}/reports/7`]: [200, { ...line, content }],
    [`GET /api/accroc/apis/${ID}/operations`]: [
      200,
      {
        servers: ["https://shop.example"],
        operations: [
          { method: "get", path: "/orders", summary: "List", deprecated: false },
          { method: "get", path: "/other", summary: "", deprecated: false },
        ],
      },
    ],
    [`GET /api/accroc/apis/${ID}/fields`]: [200, fields],
    [`PUT /api/accroc/apis/${ID}/uses`]: [200, api],
  };
  vi.stubGlobal("fetch", (url: string, options: RequestInit = {}) => {
    const route = `${options.method ?? "GET"} ${new URL(url).pathname}`;
    const headers = options.headers as Record<string, string> | undefined;
    calls.push({ route, body: options.body, link: headers?.Authorization });
    const [status, body] = answers[route] ?? [404, { detail: "Not Found" }];
    return Promise.resolve(new Response(JSON.stringify(body), { status }));
  });
  vi.stubGlobal("scrollTo", () => undefined);
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const open = (hash: string) => {
  window.location.hash = hash;
  render(<App config={{ apiUrl: "http://api.test", ssrVersion: "1" }} />);
};

describe("the example", () => {
  it("opens on its report in one click", async () => {
    open("");
    fireEvent.click(screen.getByRole("button", { name: "Open the example" }));

    expect(
      await screen.findByRole("heading", { name: "One change breaks your code" }),
    ).toBeVisible();
    expect(window.location.hash).toBe(`#link=${KEY}&api=${ID}`);
    // The link only travels in a header.
    expect(calls.filter((one) => one.route.includes("apis")).map((one) => one.link)).toContain(
      `Bearer ${KEY}`,
    );
    const item = screen.getByText(/may now be null/).closest("li")!;
    expect(item).toHaveTextContent("never null");
    expect(item).toHaveTextContent("GET /orders customer · affects customer.email");
    expect(item).toHaveTextContent("and 2 other places");
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "2 operations in the API, 1 used by you: 1 broken, 0 to check.",
    );
  });
});

describe("what the team uses", () => {
  const editing = `#link=${KEY}&api=${ID}&view=uses`;
  const saved = () => {
    const call = calls.find((one) => one.route.startsWith("PUT"));
    return (JSON.parse(String(call?.body)) as { uses: Api["uses"] }).uses;
  };

  it("is chosen by hand", async () => {
    open(editing);
    const row = (await screen.findByText("/orders")).closest("li")!;
    fireEvent.click(within(row).getByRole("button", { name: /1 field/ }));

    fireEvent.click(await screen.findByRole("checkbox", { name: /total/ }));
    fireEvent.click(screen.getByRole("button", { name: "1 field of customer" }));
    // The object is used as a whole: its field goes with it.
    expect(screen.getByRole("checkbox", { name: /email/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /customer/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /email/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save 1 operation" }));

    await waitFor(() => expect(window.location.hash).toBe(`#link=${KEY}&api=${ID}`));
    expect(saved()).toEqual([{ ...used, reads: ["200/customer/email", "200/total"] }]);
  });

  it("comes from a recording that never leaves the browser", async () => {
    open(editing);
    const recording = {
      log: {
        entries: [
          {
            request: {
              method: "GET",
              url: "https://shop.example/orders?page=SECRET",
              headers: [{ name: "Cookie", value: "SECRET" }],
            },
            response: { status: 200, content: { text: '{"total": "SECRET", "SECRET": 1}' } },
          },
        ],
      },
    };
    const file = new File([JSON.stringify(recording)], "a.har");
    fireEvent.change(await screen.findByLabelText(/recording/), { target: { files: [file] } });

    expect(await screen.findByText(/1 call recognised in 1 operation/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Save 1 operation" }));

    await waitFor(() => expect(calls.some((one) => one.route.startsWith("PUT"))).toBe(true));
    expect(saved()).toEqual([
      { ...used, sends: ["query/page"], reads: ["200/customer", "200/total"] },
    ]);
    expect(JSON.stringify(calls)).not.toContain("SECRET");
  });
});

describe("a problem", () => {
  it("is told with the sentence of the api", async () => {
    answers[`GET /api/accroc/apis/${ID}`] = [
      401,
      { detail: { message: "This link opens nothing." } },
    ];
    open(`#link=${KEY}&api=${ID}`);

    expect(await screen.findByRole("alert")).toHaveTextContent("This link opens nothing.");
  });

  it("does not show what belongs to another address", async () => {
    open(`#link=${KEY}&api=${ID}`);
    await screen.findByText(/may now be null/);

    act(() => {
      window.location.hash = "";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });

    expect(await screen.findByRole("button", { name: "Open the example" })).toBeVisible();
    expect(screen.queryByText(/may now be null/)).toBeNull();
  });
});
