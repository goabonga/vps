// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api answers, see `vps_api.pied_leve.routes`. The hours have no time zone. */
export interface Shift {
  id: string;
  post_id: string;
  starts_at: string;
  ends_at: string;
  needed: number;
  minimum: number;
}

export interface Post {
  id: string;
  name: string;
  place: string;
  skill: string;
}

export interface Away {
  id: string;
  starts_at: string;
  ends_at: string;
  unexpected: boolean;
}

export interface Volunteer {
  id: string;
  name: string;
  contact: string;
  skills: string[];
  circle: string;
  wishes: string[];
  refuses: string[];
  standby: boolean;
  secret: string;
  away: Away[];
  shifts: string[];
}

export interface Notice {
  id: string;
  volunteer_id: string;
  added: string[];
  removed: string[];
  created_at: string;
  told_at: string | null;
  seen_at: string | null;
}

export interface EventState {
  name: string;
  contact: string;
  rules: { pause: number; rest: number; day_limit: number };
  revision: number;
  expires_at: string;
  posts: Post[];
  shifts: Shift[];
  volunteers: Volunteer[];
  notices: Notice[];
  deserted: string[];
  broken: { rule: string; about: string[] }[];
}

export interface Fact {
  shift_id: string;
  rest: number | null;
  day: number;
  event: number;
  already_there: boolean;
  skill: string;
  wished: boolean;
  standby: boolean;
}

export interface Change {
  volunteer_id: string;
  added: string[];
  removed: string[];
  facts: Fact[];
}

export interface Proposal {
  changes: Change[];
  missing: number;
  under_minimum: number;
  to_fill: number;
  proven: boolean;
  lent: string[];
}

export interface Target {
  shift_id: string;
  free: string[];
  stopped: Record<string, number>;
}

export interface Answer {
  revision: number;
  targets: Target[];
  proposals: Proposal[];
}

export interface OwnShift {
  id: string;
  post: string;
  place: string;
  starts_at: string;
  ends_at: string;
  absent: boolean;
}

export interface OwnState {
  event: string;
  contact: string;
  name: string;
  expires_at: string;
  shifts: OwnShift[];
  news: { added: string[]; removed: OwnShift[] } | null;
}

export interface SheetProblem {
  sheet: string;
  line: number;
  code: string;
  value: string;
}

export interface NewEvent {
  name: string;
  contact: string;
  pause: number;
  rest: number;
  day_limit: number;
  people: string;
  shifts: string;
}

/** An error that the page explains by its code. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly problems: SheetProblem[] = [],
  ) {
    super(code);
  }
}

interface Detail {
  code?: string;
  problems?: SheetProblem[];
}

/** Calls the api for one link, whose secret goes in a header and never in an address. */
export class Client {
  constructor(
    private readonly apiUrl: string,
    private readonly secret = "",
  ) {}

  private async call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {};
    if (this.secret) {
      headers.Authorization = `Bearer ${this.secret}`;
    }
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    let response: Response;
    try {
      response = await fetch(`${this.apiUrl}/api/pied-leve${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError("unreachable");
    }
    if (response.status === 204) {
      return undefined as T;
    }
    const answer = (await response.json().catch(() => ({}))) as { detail?: Detail };
    if (!response.ok) {
      throw new ApiError(answer.detail?.code ?? "invalid", answer.detail?.problems);
    }
    return answer as T;
  }

  createEvent = (body: NewEvent) => this.call<{ secret: string }>("POST", "/events", body);
  createExample = () => this.call<{ secret: string }>("POST", "/examples");
  event = () => this.call<EventState>("GET", "/event");
  deleteEvent = () => this.call<void>("DELETE", "/event");
  addAbsence = (volunteer_id: string, starts_at: string, ends_at: string) =>
    this.call<EventState>("POST", "/event/absences", { volunteer_id, starts_at, ends_at });
  deleteAbsence = (id: string) => this.call<EventState>("DELETE", `/event/absences/${id}`);
  repairs = (now: string | null, excluded: string[]) =>
    this.call<Answer>("POST", "/event/repairs", { now, excluded });
  fills = (now: string | null) => this.call<Answer>("POST", "/event/fills", { now });
  apply = (revision: number, changes: Change[]) =>
    this.call<EventState>("POST", "/event/changes", {
      revision,
      changes: changes.map(({ volunteer_id, added, removed }) => ({
        volunteer_id,
        added,
        removed,
      })),
    });
  tell = (id: string, told: boolean) =>
    this.call<EventState>("PATCH", `/event/notices/${id}`, { told });
  addVolunteer = (name: string, contact: string, skills: string[]) =>
    this.call<EventState>("POST", "/event/volunteers", { name, contact, skills });
  changeVolunteer = (id: string, change: { standby?: boolean; alone?: boolean }) =>
    this.call<EventState>("PATCH", `/event/volunteers/${id}`, change);
  deleteVolunteer = (id: string) => this.call<EventState>("DELETE", `/event/volunteers/${id}`);
  mine = () => this.call<OwnState>("GET", "/mine");
  seen = () => this.call<OwnState>("POST", "/mine/seen");
  cannotCome = (shift_id: string) => this.call<OwnState>("POST", "/mine/absences", { shift_id });
}
