// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { expect, it } from "vitest";

import { actionLink, parseRoute } from "../../src/greffier/route";

it.each([
  ["", { name: "home" }],
  ["#/", { name: "home" }],
  ["#/actions", { name: "actions" }],
  ["#/register", { name: "register" }],
  ["#/actions/a/b.c", { name: "action", action: "a/b.c", tag: "" }],
  [actionLink("a/b", "x&y=1"), { name: "action", action: "a/b", tag: "x&y=1" }],
  ["#/actions/a/b/c", { name: "lost" }],
  ["#/actions/../b", { name: "lost" }],
])("%s", (hash, route) => {
  expect(parseRoute(hash)).toEqual(route);
});
