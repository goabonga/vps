// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { afterEach, describe, expect, it, vi } from "vitest";

import { type Lookup, Register, type Tag } from "../../src/greffier/api";
import { checkUses, judge, versionOf } from "../../src/greffier/check";
import { type Use, readWorkflow } from "../../src/greffier/workflow";

const SHA = "a".repeat(40);

function use(text: string): Use {
  const [found] = readWorkflow(`uses: ${text}`);
  if (!found) {
    throw new Error("not a line of a workflow");
  }
  return found;
}

function lookup(values: Omit<Partial<Lookup>, "tag"> & { tag?: Partial<Tag> }): Lookup {
  const { tag, ...rest } = values;
  const empty = {
    similar: null,
    versions: [],
    commit_tags: [],
    events: [],
    failure: "",
    last_read_at: null,
  };
  const defaults = { name: "v4", kind: "exact", commit: SHA, movements: 0 };
  return {
    ...empty,
    action: "a/b",
    reference: "",
    tag: tag ? ({ ...defaults, ...tag } as Tag) : null,
    ...rest,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("judge", () => {
  it.each([
    ["a/b@v4.2.2", { tag: { name: "v4.2.2" } }, "steady"],
    ["a/b@v4.2.2", { tag: { name: "v4.2.2", movements: 1 } }, "moved"],
    ["a/b@v4", { tag: { kind: "floating" as const, movements: 9 } }, "floating"],
    ["a/b@v4", { tag: { commit: null } }, "deleted"],
    ["a/b@main", {}, "unknown"],
    [`a/b@${SHA}`, {}, "unknown"],
    [`a/b@${SHA}`, { commit_tags: ["v4.2.2", "v4"] }, "pinned"],
    [`a/b@${SHA} # v4.2.2`, { commit_tags: ["v4.2.2", "v4"] }, "pinned"],
    [`a/b@${SHA} # v4`, { commit_tags: ["v4.2.2"] }, "pinned"],
    [`a/b@${SHA} # v4.2.3`, { commit_tags: ["v4.2.2", "v4"] }, "mislabelled"],
    [`a/b@${SHA} # checked by hand`, { commit_tags: ["v4.2.2"] }, "pinned"],
  ])("%s", (text, answer, verdict) => {
    expect(judge(use(text), lookup(answer)).verdict).toBe(verdict);
  });

  it("names the exact version of the commit of a floating tag", () => {
    const found = judge(use("a/b@v4"), lookup({ tag: { kind: "floating" }, versions: ["v4.2.2"] }));

    expect(found.pin).toEqual({ commit: SHA, version: "v4.2.2" });
  });
});

it("reads the version of a comment", () => {
  expect(versionOf("v4.2.2")).toBe("v4.2.2");
  expect(versionOf("tag=4.2.2 for node")).toBe("4.2.2");
  expect(versionOf("see #12")).toBe("");
});

describe("checkUses", () => {
  it("only names the actions of the list to the api", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      asked.push(url);
      const body = url.endsWith("/actions")
        ? [
            { name: "A/B", followed: true },
            { name: "o/left", followed: false },
          ]
        : lookup({});
      return Promise.resolve(new Response(JSON.stringify(body)));
    });
    const text = ["a/b@v4", "a/b@v4", "secret/thing@v1", "o/left@v1", "./here"].map(
      (name) => `- uses: ${name}`,
    );

    const found = await checkUses(new Register("http://api.test"), readWorkflow(text.join("\n")));

    expect(found.map((item) => item.verdict)).toEqual([
      "unknown",
      "unknown",
      "unfollowed",
      "unfollowed",
      "outside",
    ]);
    expect(asked).toEqual([
      "http://api.test/api/greffier/actions",
      "http://api.test/api/greffier/actions/a/b/lookup?reference=v4",
    ]);
  });

  it("says which action it could not check", async () => {
    vi.stubGlobal("fetch", (url: string) =>
      Promise.resolve(
        url.endsWith("/actions")
          ? new Response('[{"name":"a/b","followed":true}]')
          : new Response("", { status: 500 }),
      ),
    );

    const found = await checkUses(new Register("http://api.test"), readWorkflow("uses: a/b@v4"));

    expect(found[0]?.verdict).toBe("failed");
  });
});
