// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { gather, slim } from "../src/slim";

const axe = {
  url: "https://shop.example/",
  timestamp: "2026-12-01T09:00:00Z",
  testEngine: { version: "4.14.0" },
  testEnvironment: { windowWidth: 1234 },
  violations: [
    {
      id: "label",
      tags: ["wcag412"],
      impact: "critical",
      help: "Label",
      helpUrl: "https://a.example",
      nodes: [{ html: "a".repeat(5000), target: ["input"], any: [{ message: "x" }] }],
    },
  ],
  passes: [{ id: "list", tags: [], nodes: [{ html: "<ul>", target: ["ul"], all: [] }] }],
};

describe("slim", () => {
  it("keeps of axe-core only what is read", () => {
    const text = JSON.stringify(slim(axe));

    expect(text).not.toMatch(/1234|a\.example|message/);
    expect(slim(axe)).toMatchObject({
      violations: [{ id: "label", nodes: [{ html: "a".repeat(300), target: ["input"] }] }],
      passes: [{ id: "list", nodes: [{ html: "<ul>" }] }],
    });
  });

  it("keeps of Lighthouse only the accessibility", () => {
    const report = {
      lighthouseVersion: "13",
      categories: { accessibility: { auditRefs: [{ id: "label" }] }, seo: {} },
      audits: { label: { score: 1 }, "speed-index": { score: 0 } },
    };

    expect(slim(report)).toEqual({
      lighthouseVersion: "13",
      categories: { accessibility: { auditRefs: [{ id: "label" }] } },
      audits: { label: { score: 1 } },
    });
  });

  it("leaves what it does not know: the api says what is wrong", () => {
    for (const value of [null, 3, "a", [], [1], { a: 1 }, { violations: "no" }]) {
      expect(slim(value)).toEqual(value);
    }
  });
});

describe("gather", () => {
  it("opens the lists of axe-core, and not the ones of pa11y", () => {
    const issues = [{ code: "a", selector: "b" }];

    expect(gather([issues])).toBe(issues);
    expect(gather([[axe, axe], axe])).toHaveLength(3);
    expect(gather([issues, issues])).toEqual([issues, issues]);
  });
});
