// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The address of a view. The secret is after the #, which a browser never sends to a server. */

export type View =
  | { name: "home" }
  | { name: "site" | "send" | "finding" | "summary" | "links"; secret: string }
  | { name: "fault"; secret: string; number: number };

const NAMES = {
  "": "site",
  send: "send",
  finding: "finding",
  state: "summary",
  links: "links",
} as const;

export function readView(hash: string): View {
  const [secret = "", word = "", number = ""] = hash.replace(/^#\/?/, "").split("/");
  if (!/^reprise_[a-z]+_[\w-]+$/.test(secret)) {
    return { name: "home" };
  }
  if (word === "fault" && /^\d{1,6}$/.test(number)) {
    return { name: "fault", secret, number: Number(number) };
  }
  return { name: Object.hasOwn(NAMES, word) ? NAMES[word as keyof typeof NAMES] : "site", secret };
}

export function hashOf(view: View): string {
  if (view.name === "home") {
    return "#";
  }
  if (view.name === "fault") {
    return `#${view.secret}/fault/${view.number}`;
  }
  const word = Object.entries(NAMES).find(([, name]) => name === view.name)?.[0];
  return `#${view.secret}${word ? `/${word}` : ""}`;
}
