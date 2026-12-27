// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, expect, vi } from "vitest";

import { App } from "../src/App";
import type { Shed } from "../src/client";
import { type Answers, availability, KEY, type Sent, serve, shed } from "./api";

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => {
  vi.unstubAllGlobals();
  location.hash = "";
});

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

export function open(hash: string, answers: Answers): Sent[] {
  location.hash = hash;
  const sent = serve(answers);
  render(<App config={config} />);
  return sent;
}

/** The counter of the shed, with something else in it. */
export function openShed(path: string, changes: Partial<Shed> = {}, answers: Answers = {}): Sent[] {
  return open(`#/r/${KEY}/${path}`, {
    "GET /shed": { ...shed, ...changes },
    "GET /availability": availability,
    ...answers,
  });
}

export const press = (name: string | RegExp) =>
  fireEvent.click(screen.getByRole("button", { name }));
export const write = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

export async function expectAccessible() {
  // The contrasts need a real browser.
  const options = { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } };
  const { violations } = await axe.run(document.body, options);
  expect(violations.map((one) => `${one.id}: ${one.nodes[0].html}`)).toEqual([]);
}
