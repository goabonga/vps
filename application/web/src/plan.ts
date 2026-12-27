// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Change, EventState, Notice, Post, Shift, Volunteer } from "./client";
import { ownLink } from "./route";
import { dayName, dayOf, hours, minutes } from "./time";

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

/** Bar (Hall), Saturday 12 June, 18:00 – 22:00 */
function fullName(plan: Plan, id: string): string {
  const shift = plan.shifts.get(id);
  if (!shift) {
    return "";
  }
  const place = plan.posts.get(shift.post_id)?.place;
  const day = dayName(dayOf(minutes(shift.starts_at)));
  return `${postOf(plan, id)}${place ? ` (${place})` : ""}, ${day}, ${hours(shift)}`;
}

/** What to send to somebody whose shifts changed. */
export function messageFor(plan: Plan, notice: Notice): string {
  const person = plan.people.get(notice.volunteer_id);
  const lines = [`Hello ${person?.name ?? ""}, your shifts have changed (${plan.state.name}).`];
  for (const id of sorted(plan, notice.added)) {
    lines.push(`Added: ${fullName(plan, id)}.`);
  }
  for (const id of sorted(plan, notice.removed)) {
    lines.push(`No longer yours: ${fullName(plan, id)}.`);
  }
  lines.push(`Your shifts as they are now: ${ownLink(person?.secret ?? "")}`);
  return lines.join("\n");
}

/** How to reach somebody, from what was noted for them. */
export function reach(contact: string): { phone?: string; mail?: string } {
  const digits = contact.replace(/[\s.()-]/g, "");
  if (/^\+?\d{6,15}$/.test(digits)) {
    return { phone: digits };
  }
  return /^[^\s@?&]+@[^\s@?&]+$/.test(contact) ? { mail: contact } : {};
}
