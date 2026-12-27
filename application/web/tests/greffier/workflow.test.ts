// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { pinWorkflow, readWorkflow } from "../../src/greffier/workflow";

const SHA = "a".repeat(40);

describe("readWorkflow", () => {
  it("finds every way to write an action", () => {
    const text = [
      "jobs:",
      "  build:",
      "    uses: owner/repo/.github/workflows/build.yml@v1",
      "    steps:",
      "      - uses: actions/checkout@v4",
      `      - uses: "actions/cache/save@${SHA}" # v4.2.2`,
      "      - name: Trivy",
      "        uses: 'aquasecurity/trivy-action@0.28.0'",
      "      - { uses: actions/setup-node@v4, with: { node-version: 24 } }",
      "      - uses: ./local",
      "      - uses: docker://alpine:3",
    ].join("\r\n");

    expect(
      readWorkflow(text).map((use) => [use.line, use.action, use.reference, use.comment]),
    ).toEqual([
      [2, "owner/repo", "v1", ""],
      [4, "actions/checkout", "v4", ""],
      [5, "actions/cache", SHA, "v4.2.2"],
      [7, "aquasecurity/trivy-action", "0.28.0", ""],
      [8, "actions/setup-node", "v4", ""],
      [9, "", "", ""],
      [10, "", "", ""],
    ]);
  });

  it("leaves the scripts and the comments alone", () => {
    const text = [
      "steps:",
      "  # - uses: a/comment@v1",
      "  - run: |",
      "      echo 'uses: a/script@v1'",
      "",
      "      uses: a/script@v1",
      "  - uses: a/real@v1",
      "  - name: causes: a/word@v1",
    ].join("\n");

    expect(readWorkflow(text).map((use) => use.action)).toEqual(["a/real"]);
  });

  it("finds nothing in what is not a workflow", () => {
    expect(readWorkflow("")).toEqual([]);
    expect(readWorkflow("hello\n<script>uses</script>")).toEqual([]);
  });
});

describe("pinWorkflow", () => {
  function pin(text: string): string {
    const pins = readWorkflow(text).map(
      (use) => [use, { commit: SHA, version: "v4.2.2" }] as const,
    );
    return pinWorkflow(text, new Map(pins));
  }

  it("writes the commit, and the version in a comment", () => {
    expect(pin("  - uses: actions/checkout@v4\n    with:")).toBe(
      `  - uses: actions/checkout@${SHA} # v4.2.2\n    with:`,
    );
    expect(pin('  - uses: "actions/cache/save@v4"   # keep\r\n')).toBe(
      `  - uses: "actions/cache/save@${SHA}" # v4.2.2\r\n`,
    );
  });

  it("does not cut what follows on the line", () => {
    expect(pin("- { uses: a/b@v4, with: { c: d } }")).toBe(
      `- { uses: a/b@${SHA}, with: { c: d } }`,
    );
  });
});
