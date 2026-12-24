// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// The steps of a plan as a list of things to do, which the page and the Markdown share.

import type { Found } from "./compose";
import type { Action, Constraint, Evidence, Need, Step } from "./types";

export type Phase = "backup" | "before" | "upgrade" | "after";

export interface Task {
  /** Kept with what is done: it does not change when a new patch is out. */
  id: string;
  phase: Phase;
  /** Of the page itself when it is missing: the backup and the change of the tag. */
  title?: string;
  text?: string;
  condition?: string | null;
  command: string | null;
  variables: Action["variables"];
  evidence?: Evidence & { confidence?: Constraint["confidence"]; why?: string | null };
}

/** The names that Compose accepts. Another one could hide a command in what is copied. */
const NAME = /^[\w.-]+$/;

function named(name: string | null, unknown: string): string {
  return name !== null && NAME.test(name) ? name : unknown;
}

/** The command for this service and this step, as far as the page knows them. */
export function fill(command: string | null, found: Found, step: Step): string | null {
  const line = step.to.split(".").slice(0, found.known.line_size).join(".");
  return (
    command
      ?.replaceAll("<version>", step.to)
      .replaceAll("<line>", line)
      .replaceAll("<service>", named(found.service, "<service>"))
      .replaceAll("<container>", named(found.container, "<container>")) ?? null
  );
}

/** What to do for a step, in order. */
export function tasksOf(step: Step, found: Found): Task[] {
  const task = (phase: Phase, action: Action): Task => ({
    id: `${step.id}/${action.id}`,
    phase,
    title: action.title,
    text: action.text,
    condition: action.condition,
    command: fill(action.command, found, step),
    variables: action.variables,
    evidence: action,
  });
  const service = named(found.service, "<service>");
  return [
    {
      id: `${step.id}/backup`,
      phase: "backup",
      text: step.backup.text,
      command: fill(step.backup.command, found, step),
      variables: [],
      evidence: step.backup,
    },
    ...step.before.map((action) => task("before", action)),
    ...step.upgrade.map((action) => task("upgrade", action)),
    // An action that upgrades says how the new version is installed.
    ...(step.upgrade.length > 0
      ? []
      : [
          {
            id: `${step.id}/tag`,
            phase: "upgrade" as const,
            command: `docker compose pull ${service} && docker compose up -d ${service}`,
            variables: [],
          },
        ]),
    ...step.after.map((action) => task("after", action)),
  ];
}

/** The needs that somebody has to look at. */
export function warnings(step: Step): Need[] {
  return step.needs.filter(({ state }) => state !== "met");
}

const OLD = 180 * 24 * 3600 * 1000;

/** Whether the page of a rule was not checked for a long time. */
export function isOld(verifiedOn: string, now = Date.now()): boolean {
  return now - Date.parse(verifiedOn) > OLD;
}
