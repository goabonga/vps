// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Says what the register knows of each action of a workflow. */

import type { Action, Lookup, Register } from "./api";
import { COMMIT, type Use } from "./workflow";

/**
 * outside: not a repository of GitHub; unfollowed: not in the list; unknown: neither a tag nor a
 * commit that was read; steady: an exact version that never moved; floating: a tag that is made
 * to move; moved: an exact version that moved; deleted: a tag that is gone; pinned: a commit;
 * mislabelled: a commit that is not the version of its comment.
 */
export type Verdict =
  | "outside"
  | "unfollowed"
  | "unknown"
  | "steady"
  | "floating"
  | "moved"
  | "deleted"
  | "pinned"
  | "mislabelled"
  | "failed";

export interface Checked {
  use: Use;
  verdict: Verdict;
  lookup: Lookup | null;
  /** What to write instead of the tag. */
  pin: { commit: string; version: string } | null;
}

const VERSION = /^v?\d+(?:\.\d+)*(?:[-+.][\w.-]+)?/i;

/** The version that the comment of a pinned action gives, such as `v4.2.2` in `# v4.2.2`. */
export function versionOf(comment: string): string {
  return VERSION.exec(comment.replace(/^tag[=:]\s*/, ""))?.[0] ?? "";
}

export function judge(use: Use, lookup: Lookup): Checked {
  const { tag } = lookup;
  if (!tag) {
    if (!COMMIT.test(use.reference)) {
      return { use, verdict: "unknown", lookup, pin: null };
    }
    const version = versionOf(use.comment);
    // "v4" is right for a commit of v4.2.2, that v4 may have left since.
    const right = lookup.commit_tags.some(
      (name) => name === version || name.startsWith(`${version}.`),
    );
    const known = lookup.commit_tags.length > 0;
    const verdict = !known ? "unknown" : version && !right ? "mislabelled" : "pinned";
    return { use, verdict, lookup, pin: null };
  }
  if (!tag.commit) {
    return { use, verdict: "deleted", lookup, pin: null };
  }
  const pin = { commit: tag.commit, version: lookup.versions[0] ?? tag.name };
  if (tag.kind !== "exact") {
    return { use, verdict: "floating", lookup, pin };
  }
  return { use, verdict: tag.movements ? "moved" : "steady", lookup, pin };
}

/** How many questions wait for an answer at the same time. */
const PARALLEL = 6;

/**
 * Checks the actions of a workflow. Only the ones of the list are asked for: the name of the
 * others, which may be private, is not sent.
 */
export async function checkUses(
  register: Register,
  uses: Use[],
  signal?: AbortSignal,
): Promise<Checked[]> {
  const actions = await register.get<Action[]>("/actions", {}, signal);
  const followed = new Set(actions.filter((a) => a.followed).map((a) => a.name.toLowerCase()));
  const answers = new Map<string, Lookup | null>();
  const key = (use: Use) => `${use.action.toLowerCase()}@${use.reference}`;
  const waiting = new Map(
    uses.filter((use) => followed.has(use.action.toLowerCase())).map((use) => [key(use), use]),
  );
  const queue = [...waiting];
  const work = async () => {
    for (let next = queue.shift(); next; next = queue.shift()) {
      const [name, use] = next;
      const found = register.get<Lookup>(
        `/actions/${use.action}/lookup`,
        { reference: use.reference },
        signal,
      );
      answers.set(name, await found.catch(() => null));
    }
  };
  await Promise.all(Array.from({ length: PARALLEL }, work));
  signal?.throwIfAborted();
  return uses.map((use) => {
    if (!use.action || !followed.has(use.action.toLowerCase())) {
      return { use, verdict: use.action ? "unfollowed" : "outside", lookup: null, pin: null };
    }
    const lookup = answers.get(key(use));
    return lookup ? judge(use, lookup) : { use, verdict: "failed", lookup: null, pin: null };
  });
}
