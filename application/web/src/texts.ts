// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// The words of the page. The ones of the rules come from the api.

import type { Refusal } from "./api";
import type { Problem } from "./compose";
import type { Phase } from "./tasks";
import type { Destination, Need, Status } from "./types";

export const texts = {
  title: "Escales",
  tagline: "The safe route from the version you run to the current one.",
  pitch:
    "Paste your Docker Compose file. You get the upgrades in order: where to stop, what to back up, which variable to rename. Every step gives its official source.",
  departure: "Your Compose file",
  departureHint: "docker-compose.yml or compose.yaml",
  placeholder: "services:\n  nextcloud:\n    image: nextcloud:31.0.2-apache",
  privacyTitle: "Your file stays in your browser.",
  privacy:
    "It often holds passwords: it is read here, on this page, and is never sent. Only the names and the tags of the images that we recognise leave it, and you see them first.",
  read: "Read the file",
  openFile: "Choose a file",
  example: "Try with an example",
  exampleNote: "This is an example: an installation that we made up, with fake passwords.",
  loading: "Loading the catalogue…",
  problems: {
    "too-large": "This file is larger than 1 MB: it is probably not a Compose file.",
    "not-yaml": "This text is not valid YAML.",
    "no-services": "There is no “services:” in this text. Paste the whole Compose file.",
    "too-many": "More than 30 services are recognised: paste a part of the file at a time.",
  } satisfies Record<Problem, string>,
  line: (line: number) => `Look at line ${line}.`,
  refusals: {
    away: "The server does not answer. Check your connection, then try again.",
    gone: "There is no such stack, or it was deleted. Check that the link is complete.",
    "too-often": "Too many requests in a short time. Try again in a few minutes.",
    refused: "The server refused this request. Check the versions that you typed.",
    full: "Saved stacks are not available for now. The route itself still is.",
  } satisfies Record<Refusal, string>,
  retry: "Try again",
  recognised: "Recognised services",
  nothingRecognised: "No image of this file is in our catalogue.",
  nothingRecognisedHint: "Nothing was sent. This is what we cover for now:",
  service: "Service",
  runs: "Current version",
  runsHint: (written: string) => `The tag “${written}” does not say the version.`,
  runsAssumed: (version: string) =>
    `${version} is the default value of the file. If your .env gives another one, type it.`,
  runsWrong: (example: string) => `Type a version such as ${example}.`,
  goal: "Destination",
  goalNewest: "The newest possible",
  goalDatabase: "As your applications need",
  ignored: (count: number) => (count === 1 ? "1 service left out" : `${count} services left out`),
  ignoredHint: "Their names did not leave this page. No rule covers them.",
  noImage: "no image",
  sent: "What will be sent, and nothing else",
  trace: "Trace the route",
  tracing: "Working out the route…",
  back: "Change the file",
  route: "Your route",
  progress: (done: number, all: number) => `${done} of ${all} tasks done`,
  stops: (count: number) => (count === 1 ? "1 upgrade" : `${count} upgrades`),
  noStops: "Nothing to do: no upgrade to plan for these services.",
  noAnswer:
    "No route to show. It does not mean that there is nothing to do: read the reason of each service.",
  statuses: {
    route: "on its way",
    "up-to-date": "up to date",
    "needs-version": "unknown version",
    prerelease: "trial version",
    "too-old": "too old for our rules",
    ahead: "newer than our rules",
    backwards: "older destination",
    "no-route": "no route",
    "not-covered": "recognised, not covered",
  } satisfies Record<Status, string>,
  explain: (status: Status, name: string, from: string | null): string | null =>
    ({
      route: null,
      "up-to-date": null,
      "needs-version": `Give the version of ${name} to get its route.`,
      prerelease: `The notes say nothing of an upgrade from a trial version of ${name}.`,
      "too-old": `We did not check the upgrades of ${name} from before version ${from}. We would rather say nothing than guess.`,
      ahead: `The notes of this version of ${name} are not in our rules yet. There is nothing sure to say.`,
      backwards: `Going back to an older ${name} takes a backup, not a route.`,
      "no-route": `The known rules leave no way for ${name}. Read its documentation.`,
      "not-covered": `We recognise ${name}, but have no rules for its upgrades yet.`,
    })[status],
  choices: {
    asked: null,
    newest: null,
    kept: "stays where it is: your applications accept it",
    needed: "no further than what your applications accept",
    "end-of-life": "its version is no longer maintained",
  } satisfies Record<NonNullable<Destination["choice"]>, string | null>,
  unread: (name: string, versions: string, last: string) =>
    `${name} ${versions} is out, but its notes are not in our rules yet: the route ends at ${last}.`,
  why: "Why to stop here",
  onlyIf: "Condition",
  phases: {
    backup: "Back up",
    before: "Before",
    upgrade: "Upgrade",
    after: "After",
  } satisfies Record<Phase, string>,
  backupTitle: "Back up, and check the backup",
  tagTitle: (tag: string) => `Move the tag to ${tag}`,
  tagSame: (tag: string) => `Keep the tag ${tag} and pull the image again`,
  tagUnknown: (version: string) => `Install version ${version}`,
  tagText: "Change the Compose file, then wait until the service answers again.",
  tagCheck: "The new tag is guessed from the old one: check that it exists.",
  tagUnknownText: "Your tag gives no version: set this one in the Compose file or in .env.",
  variableNew: "to add",
  variableGone: "to remove",
  becomes: "becomes",
  source: "Source:",
  verified: (date: string) => `checked on ${date}`,
  old: "old rule, to read again",
  interpreted: "Implied, not written",
  copy: "Copy",
  copied: "Copied",
  needs: (need: Need, name: string) => {
    const { minimum, maximum } = need.rule;
    const limits = [minimum && `${minimum} at least`, maximum && `${maximum} at most`];
    const wanted = `${name} ${limits.filter(Boolean).join(", ")}`;
    return {
      met: `Needs ${wanted}.`,
      unmet: `Needs ${wanted}. Yours is ${need.found}.`,
      absent: `If you use ${name}: it takes ${limits.filter(Boolean).join(", ")}.`,
      ambiguous: `Needs ${wanted}. Check it: we do not know which one it uses, or its version.`,
    }[need.state];
  },
  broken: (versions: string) => `Does not work with ${versions}.`,
  conflict:
    "This step and another one wait for each other. The proposed order leaves a moment when a version is not accepted: read both notes before you start.",
  arrival: "Arrival",
  arrivalText: "Keep the backups for a few days, while you check everything.",
  save: "Keep this route",
  saveText:
    "A secret link lets you tick the tasks over several days. It keeps the images, the versions and what is ticked, without a name or an address: when you open it again, the commands say <service>.",
  saveButton: "Create a secret link",
  saved: "Your secret link",
  savedText: (date: string) =>
    `Whoever has this link can read, change and delete this route. We only keep a fingerprint of it: once lost, it cannot be found again. Without a visit, everything is deleted on ${date}.`,
  saving: "Saving…",
  savedNow: "Saved.",
  notSaved: "Not saved.",
  copyLink: "Copy the link",
  remove: "Delete",
  removeSure: "Delete for ever?",
  removeYes: "Yes, delete",
  cancel: "Cancel",
  removed: "This route is deleted from our database.",
  markdown: "Export to Markdown",
  restart: "New route",
  catalogue: "What we cover",
  catalogueText:
    "Every rule quotes the sentence of the official page that says it, with the day when it was checked there. Outside of these versions, we answer “unknown”.",
  covers: (from: string, to: string) => `from ${from} to ${to}`,
  rules: (count: number, date: string) => `${count} rules, checked on ${date}`,
  releasesOn: (date: string) => `We last looked for new releases on ${date}.`,
  limits: "What this page does not do",
  limitsList: [
    "It runs nothing: every upgrade is yours to make.",
    "Its rules were written with an AI, from the official pages. No expert of these applications has reviewed them yet.",
    "It does not know your extensions, your plugins or your configuration.",
    "It can be wrong: read the source before a step that touches your data.",
  ],
  state: "State of the service",
};

const DAY = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });

/** A day, such as 24 December 2026. */
export const day = (date: string): string => DAY.format(new Date(date));
