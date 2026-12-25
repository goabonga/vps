// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import type { Field, Operation, Use } from "../src/client";
import { matchOperations, merged, readHar, usageOf } from "../src/har";

const operation = (method: string, path: string): Operation => ({
  method,
  path,
  summary: "",
  deprecated: false,
});
const OPERATIONS = [
  operation("get", "/orders/{id}"),
  operation("get", "/orders/last"),
  operation("get", "/orders"),
  operation("post", "/orders"),
];
const SERVERS = ["https://api.shop.example/v1", "https://{region}.shop.example/v1"];

function field(address: string, values?: Field["values"]): Field {
  return { address, type: "", required: false, ...(values && { values }) };
}

interface Call {
  method?: string;
  url: string;
  status?: number;
  sent?: unknown;
  form?: string;
  received?: unknown;
}

function har(...calls: Call[]): string {
  const entries = calls.map(({ method = "GET", url, status = 200, sent, form, received }) => ({
    request: {
      method,
      url,
      headers: [
        { name: "Authorization", value: "Bearer SECRET" },
        { name: "X-Trace", value: "SECRET" },
      ],
      cookies: [{ name: "session", value: "SECRET" }],
      postData: form
        ? { mimeType: "application/x-www-form-urlencoded", text: form }
        : sent && { mimeType: "application/json", text: JSON.stringify(sent) },
    },
    response: { status, content: { text: JSON.stringify(received) } },
  }));
  return JSON.stringify({ log: { entries } });
}

const find = (text: string) => matchOperations(readHar(text), OPERATIONS, SERVERS);

function use(text: string, sends: Field[], reads: Field[]): Use {
  const [first] = find(text).matched;
  if (!first) throw new Error("no operation was recognised");
  return usageOf(first, { sends, reads, partial: false });
}

describe("matchOperations", () => {
  const names = (text: string) => find(text).matched.map((one) => one.operation.path);

  it("prefers the path that is written to the one that takes anything", () => {
    expect(names(har({ url: "https://api.shop.example/v1/orders/last" }))).toEqual([
      "/orders/last",
    ]);
    expect(names(har({ url: "https://api.shop.example/v1/orders/42?x=1" }))).toEqual([
      "/orders/{id}",
    ]);
  });

  it("leaves the calls to others aside", () => {
    const { matched, others } = find(
      har(
        { url: "https://api.shop.example/v1/orders" },
        { url: "https://stats.example/v1/orders" },
        { url: "https://api.shop.example/v1/orders/1/lines" },
        { url: "https://api.shop.example/v1/orders", method: "DELETE" },
      ),
    );

    expect(matched).toHaveLength(1);
    expect(others).toBe(3);
  });

  it("only looks at the paths when no server is known", () => {
    expect(names(har({ url: "http://127.0.0.1:9000/proxy/orders/7" }))).toEqual(["/orders/{id}"]);
  });
});

describe("usageOf", () => {
  const url = "https://api.shop.example/v1/orders";

  it("tells which fields were sent and received", () => {
    const text = har({
      method: "POST",
      url: `${url}?dry=1&unknown=2`,
      sent: { customer: { email: "ada@example.org" }, lines: [{ sku: "A" }, { sku: "B" }] },
      received: { id: "o_1", tags: ["new"], lines: [], parent: null, owner: "u_1" },
    });

    expect(
      use(
        text,
        [
          field("query/dry"),
          field("header/x-trace"),
          field("body"),
          field("body/customer"),
          field("body/customer/email"),
          field("body/lines"),
          field("body/lines/*"),
          field("body/lines/*/sku"),
        ],
        [
          field("200"),
          field("200/id"),
          field("200/tags"),
          field("200/tags/*"),
          field("200/lines"),
          field("200/lines/*"),
          field("200/lines/*/sku"),
          field("200/parent"),
          field("200/parent/id"),
          field("200/owner"),
          field("200/owner/id"),
        ],
      ),
    ).toEqual({
      method: "post",
      path: "/orders",
      sends: ["body/customer/email", "body/lines/*/sku", "header/x-trace", "query/dry"],
      // Neither the empty list nor the null says which of their fields matter.
      reads: ["200/id", "200/owner", "200/tags"],
      values: {},
    });
  });

  it("lets no value and no unknown name out", () => {
    const text = har({
      method: "POST",
      url,
      sent: { SECRET: "SECRET", status: "SECRET", kind: "gift", by: { "ada@SECRET": 1 } },
      received: { SECRET: { id: "SECRET" }, error: "SECRET" },
    });

    const found = use(
      text,
      [
        field("body"),
        field("body/status", ["open"]),
        field("body/kind", ["gift", "sale"]),
        field("body/by"),
        field("body/by/*"),
      ],
      [field("200"), field("200/error")],
    );

    expect(JSON.stringify(found)).not.toContain("SECRET");
    expect(found.values).toEqual({ "body/kind": ["gift"] });
    expect(found.sends).toEqual(["body/by", "body/kind", "body/status"]);
  });

  it("reads the lists of a form", () => {
    const text = har({ method: "POST", url, form: "items[0][price]=p&expand[]=x&items[1][n]=2" });

    const { sends } = use(
      text,
      [
        field("body"),
        field("body/items"),
        field("body/items/*"),
        field("body/items/*/price"),
        field("body/items/*/n"),
        field("body/expand"),
        field("body/expand/*"),
      ],
      [],
    );

    expect(sends).toEqual(["body/expand", "body/items/*/n", "body/items/*/price"]);
  });

  it("finds the answer that describes a status", () => {
    const text = har({ url, status: 204 }, { url, status: 201, received: { id: 1 } });

    expect(use(text, [], [field("2XX"), field("2XX/id")]).reads).toEqual(["2XX/id"]);
  });
});

describe("readHar", () => {
  it.each(["", "[]", "null", "{}", '{"log": 1}', '{"log": {"entries": {}}}'])(
    "refuses %j",
    (text) => {
      expect(() => readHar(text)).toThrow("HAR");
    },
  );

  it("skips the calls that make no sense", () => {
    const entries = [null, 1, {}, { request: { method: "GET", url: "?" } }, { request: null }];

    expect(readHar(JSON.stringify({ log: { entries } }))).toEqual([]);
  });
});

describe("merged", () => {
  it("keeps the whole object that was chosen by hand", () => {
    const mine = { method: "get", path: "/", sends: [], reads: ["200/customer"], values: {} };
    const found = { ...mine, reads: ["200/customer/email", "200/id"] };

    expect(merged(mine, found).reads).toEqual(["200/customer", "200/id"]);
  });
});
