// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { buildFile, fileName, readFile } from "../src/handoverFile";
import { handover, log } from "./data";

describe("the handover file", () => {
  it("gives back exactly the data that it was made from", () => {
    expect(JSON.parse(readFile(buildFile(handover, log)))).toEqual(handover);
    expect(readFile(JSON.stringify(handover))).toBe(JSON.stringify(handover));
  });

  it("reads alone: the dates, the papers and who owes what", () => {
    const page = new DOMParser().parseFromString(buildFile(handover, log), "text/html");
    const text = page.querySelector("main")!.textContent!.replace(/\s+/g, " ");

    expect(text).toContain("Red folder");
    expect(text).toContain("before 10 January 2030");
    expect(text).toContain("Upper 667 shares €6.68");
  });

  it("writes what somebody typed as text, and never as a page", () => {
    const nasty = `</script><img src=x onerror="alert(1)"><!--<script>'&amp;`;
    const file = {
      ...handover,
      name: nasty,
      expenses: [{ ...handover.expenses[0]!, label: nasty, key_name: nasty }],
    };
    const entries = log.entries.map((entry) => ({ ...entry, title: nasty, note: nasty }));
    const text = buildFile(file, { ...log, entries });
    const page = new DOMParser().parseFromString(text, "text/html");

    expect(page.querySelectorAll("img")).toHaveLength(0);
    expect(page.querySelectorAll("script")).toHaveLength(1);
    expect(page.querySelector("h1")!.textContent!.trim()).toBe(nasty);
    expect(JSON.parse(readFile(text))).toEqual(file);
  });

  it.each(["", "{", "null", "<p>Hello</p>", '{"format":"other"}', "\u0000"])(
    "says that %j is not one",
    (text) => {
      expect(readFile(text)).toBe("");
    },
  );

  it("has a name that every system accepts", () => {
    const named = (name: string) => fileName({ ...handover, name });

    expect(named("14 bis, rue de l'Évêché")).toBe(
      "handover-14-bis-rue-de-l-eveche-2026-12-24.html",
    );
    expect(named("../../")).toBe("handover-building-2026-12-24.html");
  });
});
