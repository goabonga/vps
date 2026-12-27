// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The words of the interface, and how it writes dates and numbers. */

import type { Event, Kind } from "./api";
import type { Verdict } from "./check";

export const t = {
  skip: "Skip to the content",
  menu: "Pages",
  home: "Check",
  actions: "Actions",
  register: "Register",
  title: "A tag can change its commit. Greffier writes it down.",
  intro: (actions: number) =>
    `Every hour, Greffier reads the tags of ${actions} GitHub Actions and writes what changed in a signed register. Once a line is written, nobody can change it without being seen.`,
  introEmpty:
    "Greffier reads the tags of the most used GitHub Actions and writes what changed in a signed register.",
  loading: "Reading the register…",
  retry: "Try again",
  errors: {
    network: "The register does not answer. Check your connection, then try again.",
    busy: "Too many requests in a minute. Wait a little, then try again.",
    server: "The register had a problem. Try again in a moment.",
  },
  temporary:
    "Development register: its heads are signed with a temporary key, which proves nothing.",
  demonstration: "Demonstration data: these actions and these movements are invented.",
  empty: "The register is empty: the first reading has not happened yet.",
  late: (when: string) => `The last reading was on ${when}: it should be less than two hours old.`,

  paste: "Paste a workflow file",
  pasteHelp:
    "The file stays in your browser. Only the name and the version of the actions that Greffier follows are sent to it.",
  check: "Check",
  checking: "Checking…",
  example: "Try an example",
  clear: "Clear",
  nothing:
    "There is no “uses:” line in this text. Paste the content of a file of .github/workflows/.",
  tooLong: "This text is too long for a workflow (200,000 characters at most).",
  found: (count: number) =>
    count !== 1 ? `${count} actions in this file` : "1 action in this file",
  line: (line: number) => `Line ${line}`,
  verdicts: {
    outside: "Not on GitHub",
    unfollowed: "Not followed",
    unknown: "Not in the register",
    steady: "Has not moved",
    floating: "Floating tag",
    moved: "Moved",
    deleted: "Deleted",
    pinned: "Pinned",
    mislabelled: "Wrong comment",
    failed: "Not checked",
  } satisfies Record<Verdict, string>,
  details: {
    outside: "A local path or an image: there is no tag to follow.",
    unfollowed: "This action is not in the list of Greffier. Its name was not sent.",
    unknownTag: "Greffier never read this tag. It may be a branch, which changes with each commit.",
    similar: (tag: string) => `This tag does not exist, or not any more. The tag ${tag} does.`,
    unknownCommit:
      "No tag that Greffier read pointed to this commit. Check that it comes from this repository.",
    steady: (since: string) => `Same commit since it was first read, on ${since}.`,
    floating: (moves: number, since: string) =>
      moves
        ? `Made to move: ${moves} movement${moves !== 1 ? "s" : ""} since ${since}.`
        : `Made to move: no movement since ${since}.`,
    moved: (when: string) =>
      `An exact version should not move, and this one changed its commit on ${when}. Read its history before you pin it.`,
    deleted: (when: string) => `This tag is gone since ${when}.`,
    pinned: (versions: string) => `This commit is the one of ${versions}.`,
    mislabelled: (comment: string, versions: string) =>
      `The comment says ${comment}, but the register knows this commit as ${versions}.`,
    failed: "The register did not answer for this action. Check again.",
  },
  pinTo: "Write this instead",
  pinned: "Pinned file",
  pinnedHelp: (count: number) =>
    `${count} tag${count !== 1 ? "s" : ""} replaced with the current commit. The exact versions that moved are left as they are. A pinned commit is not a reviewed commit.`,
  copy: "Copy",
  copied: "Copied",
  copyFailed: "Copy refused: select the text",

  movements: "Last movements",
  kinds: { exact: "Exact versions", floating: "Floating tags", other: "Others" } satisfies Record<
    Kind,
    string
  >,
  kind: { exact: "exact version", floating: "floating", other: "other" } satisfies Record<
    Kind,
    string
  >,
  all: "All",
  show: "Show",
  none: {
    exact: (since: string) =>
      `No exact version has moved since the register opened, on ${since}. This is what they are meant for.`,
    other: (since: string) => `No such movement since the register opened, on ${since}.`,
  },
  more: "Show more",
  feed: "Atom feed",
  entries: (size: string) => `${size} entries`,
  entry: (position: string) => `Entry ${position}`,
  events: {
    first: "first reading",
    new: "new tag",
    moved: "moved",
    deleted: "deleted",
    returned: "came back",
  } satisfies Record<Event["event"], string>,
  many: { moved: "moved", deleted: "deleted", returned: "came back" } as Record<string, string>,
  sameCommit: "all to the same commit",
  eachTag: "See each tag",
  from: "from",
  to: "to",
  between: (start: string, end: string) => `between ${start} and ${end}`,
  onceAt: (when: string) => `on ${when}`,
  compare: "Compare",
  commitOf: (sha: string) => `Commit ${sha} on GitHub`,
  notJudged:
    "Greffier says that a tag moved, never why. A movement is often legitimate: only the author of the action knows.",

  actionsTitle: "Followed actions",
  search: "Find an action",
  noAction: (text: string) => `No followed action holds “${text}”.`,
  propose: "The list is a file of the repository: propose one with a pull request.",
  count: (count: number) => (count !== 1 ? `${count} actions` : `${count} action`),
  tags: (count: number) => (count !== 1 ? `${count} tags` : `${count} tag`),
  exactMoves: (count: number) =>
    count !== 1 ? `${count} exact versions moved` : `${count} exact version moved`,
  unread: "The last reading failed",

  onGithub: "See on GitHub",
  noSuchAction: "Greffier does not follow this action.",
  readSince: (first: string, last: string) =>
    `Read every hour since ${first}. Last reading on ${last}.`,
  readFailed: (reason: string) =>
    `The last reading failed (${reason}). What follows comes from the one before.`,
  unfollowed: "This action is no longer in the list: its history stops there.",
  past: "What did this tag point to on that date?",
  tag: "Tag",
  date: "Date and time (UTC)",
  ask: "Ask",
  pastAnswers: {
    when: (when: string) => `On ${when},`,
    certain: "pointed to",
    gone: "was deleted.",
    between: "changed around this date, between two readings. Before, it pointed to",
    unread: "was not read again since this date. The last time, it pointed to",
    unknown: "Greffier had not read this tag yet on this date.",
    future: "This date has not come yet.",
    nothing: "nothing (deleted tag)",
  },
  proof: "Proof:",
  tagsTitle: "Tags",
  searchTag: "Find a tag",
  noTag: "No tag matches.",
  history: "History",
  historyOf: (tag: string) => `History of ${tag}`,
  steadyTag: "has not moved",
  moves: (count: number) => (count !== 1 ? `${count} movements` : `${count} movement`),
  gone: "deleted",
  badge: "Badge for a README:",

  registerTitle: "The register",
  registerIntro:
    "Each entry is a leaf of a Merkle tree (RFC 6962), as in the logs of the certificates of the web. At each reading, the head of the tree is signed: it sums up all the entries.",
  head: "Signed head",
  key: "Public key",
  verify: "Check without trusting us",
  verifyHelp:
    "This program copies the register, computes the tree again, checks the signature and replays each movement. Take it, and the key, from the GitHub repository rather than from here. Keep the copy: the next check fails if the past changed.",
  proves: "What this proves",
  provesList: [
    "An entry of the register was not changed nor removed since someone has a copy of it.",
    "Each reading holds the hash of all the tags: what did not move is written too.",
  ],
  provesNot: "What this does not prove",
  provesNotList: [
    "That Greffier read well: you have to believe that it writes what GitHub answered.",
    "That a tag did not move and come back between two readings, an hour apart.",
    "That a commit is safe. Greffier does not read the code.",
  ],
  rounds: "Last readings",
  roundRead: (read: number, tags: string) => `${read} actions read, ${tags} tags`,
  roundFailed: (names: string) => `Not read: ${names}`,

  lost: "This page does not exist.",
  back: "Go back to the check",
  versions: "Versions:",
};

const DAY = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });
const DATE = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });
const TIME = new Intl.DateTimeFormat("en-GB", { timeStyle: "short", timeZone: "UTC" });
const NUMBER = new Intl.NumberFormat("en-GB");

export const day = (at: string): string => DAY.format(new Date(at));

/** A moment, always in UTC as the register writes it. */
export const moment = (at: string): string =>
  `${DATE.format(new Date(at))}, ${TIME.format(new Date(at))} UTC`;

export const number = (value: number): string => NUMBER.format(value);
