// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Change, EventState, Post, Shift, Volunteer } from "./client";
import { dayOf, hours, minutes } from "./time";

/** The event, with what the page looks for at hand. */
export interface Plan {
  state: EventState;
  shifts: Map<string, Shift>;
  posts: Map<string, Post>;
  people: Map<string, Volunteer>;
  /** The days that have a shift, in order. */
  days: number[];
}

export function planOf(state: EventState): Plan {
  const days = new Set(state.shifts.map((shift) => dayOf(minutes(shift.starts_at))));
  return {
    state,
    shifts: new Map(state.shifts.map((shift) => [shift.id, shift])),
    posts: new Map(state.posts.map((post) => [post.id, post])),
    people: new Map(state.volunteers.map((person) => [person.id, person])),
    days: [...days].sort((one, other) => one - other),
  };
}

export function postOf(plan: Plan, shift: string): string {
  return plan.posts.get(plan.shifts.get(shift)?.post_id ?? "")?.name ?? "";
}

/** Bar, 18:00 – 22:00 */
export function shiftName(plan: Plan, id: string): string {
  const shift = plan.shifts.get(id);
  return shift ? `${postOf(plan, id)}, ${hours(shift)}` : "";
}

/** In the order of the clock. */
export function sorted(plan: Plan, shifts: string[]): string[] {
  const start = (id: string) => minutes(plan.shifts.get(id)?.starts_at ?? "1970-01-01T00:00");
  return shifts.filter((id) => plan.shifts.has(id)).sort((one, other) => start(one) - start(other));
}

export function isAbsent(person: Volunteer, shift: Shift): boolean {
  return person.away.some(
    (away) => away.unexpected && away.starts_at < shift.ends_at && shift.starts_at < away.ends_at,
  );
}

export type Status = "there" | "absent" | "coming" | "leaving";

export interface Seat {
  person: Volunteer;
  status: Status;
}

/** Who is on each shift, once the changes that the page shows in advance are made. */
export function seatsOf(plan: Plan, preview: Change[]): Map<string, Seat[]> {
  const seats = new Map<string, Seat[]>(plan.state.shifts.map((shift) => [shift.id, []]));
  const changes = new Map(preview.map((change) => [change.volunteer_id, change]));
  for (const person of plan.state.volunteers) {
    const change = changes.get(person.id);
    for (const id of person.shifts) {
      const shift = plan.shifts.get(id);
      if (!shift) {
        continue;
      }
      const absent = isAbsent(person, shift);
      const leaving = change?.removed.includes(id);
      seats.get(id)?.push({ person, status: absent ? "absent" : leaving ? "leaving" : "there" });
    }
    for (const id of change?.added ?? []) {
      seats.get(id)?.push({ person, status: "coming" });
    }
  }
  return seats;
}

/** The free places of a shift. */
export function free(shift: Shift, seats: Seat[]): number {
  const working = seats.filter(({ status }) => status === "there" || status === "coming");
  return Math.max(0, shift.needed - working.length);
}

/** How to reach somebody, from what was noted for them. */
export function reach(contact: string): { phone?: string; mail?: string } {
  const digits = contact.replace(/[\s.()-]/g, "");
  if (/^\+?\d{6,15}$/.test(digits)) {
    return { phone: digits };
  }
  return /^[^\s@?&]+@[^\s@?&]+$/.test(contact) ? { mail: contact } : {};
}
