// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// What the api answers: application/api/src/vps_api/escales.py and the rules of
// application/escales/src/vps_escales/rules.py.

export interface Evidence {
  source: string;
  quote: string;
  verified_on: string;
}

export interface Rule extends Evidence {
  id: string;
  confidence: "documented" | "interpreted";
  why: string | null;
}

export interface Constraint extends Rule {
  kind: string;
  text: string;
  condition?: string | null;
}

export interface Action extends Rule {
  title: string;
  text: string;
  condition: string | null;
  variables: { old: string | null; new: string | null }[];
  command: string | null;
}

export interface Need {
  rule: Rule & {
    service: string;
    minimum: string | null;
    maximum: string | null;
    broken: string[];
  };
  state: "met" | "unmet" | "absent" | "ambiguous";
  found: string | null;
}

export interface Step {
  id: string;
  service: number;
  start: string;
  to: string;
  new_tag: string | null;
  new_line: boolean;
  reasons: Constraint[];
  backup: Evidence & { text: string; command: string | null };
  before: Action[];
  upgrade: Action[];
  after: Action[];
  needs: Need[];
  conflict: boolean;
}

export type Status =
  | "route"
  | "up-to-date"
  | "needs-version"
  | "prerelease"
  | "too-old"
  | "ahead"
  | "backwards"
  | "no-route"
  | "not-covered";

export interface Destination {
  application: string;
  status: Status;
  version: string | null;
  target: string | null;
  choice: "asked" | "newest" | "kept" | "needed" | "end-of-life" | null;
  choices: string[];
  unread: string[];
}

export interface Plan {
  services: Destination[];
  steps: Step[];
}

export interface Known {
  id: string;
  name: string;
  role: string;
  homepage: string;
  /** What the other applications call it when they need it. */
  provides: string | null;
  covered: boolean;
  images: { name: string; pattern: string | null }[];
  line_size: number;
  rules: number;
  documented_from: string | null;
  reviewed_to: string | null;
  verified_on: string | null;
  versions: string[];
  checked_on: string | null;
  unread: string[];
}

/** What is sent for a service, and nothing else. */
export interface Service {
  image: string;
  tag: string;
  version?: string;
  target?: string;
}

export interface Stack {
  services: Service[];
  done: string[];
  kept_until: string;
}
