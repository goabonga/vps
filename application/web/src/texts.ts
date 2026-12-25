// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { ApiError, type SheetProblem } from "./client";

const ERRORS: Record<string, string> = {
  unreachable: "The service does not answer. Check the connection, then try again.",
  unavailable: "The service is not available for the moment. Try again shortly.",
  unknown_link: "This link opens nothing: it is incomplete, or the event was deleted.",
  too_many: "Too many requests in a short time. Wait a little.",
  busy: "Other plans are being computed. Try again shortly.",
  full: "The service takes no new event for now.",
  changed: "The plan changed in the meantime. Here are new proposals.",
  broken_rule: "This change would break a rule of the event.",
  name_twice: "Somebody has this name already. Add an initial.",
  too_many_people: "This event has reached its largest number of volunteers.",
  too_many_absences: "Too many absences are noted for this person.",
  too_large: "The text that was sent is too long.",
  over: "This event is already over.",
  too_far: "This event is more than a year away.",
  sheets: "Some lines cannot be read.",
};

export function errorText(error: unknown): string {
  const code = error instanceof ApiError ? error.code : "";
  return ERRORS[code] ?? "This request could not be handled. Check what you entered.";
}

const PROBLEMS: Record<string, (value: string) => string> = {
  unknown_column: (value) => `the column “${value}” is not known`,
  column_twice: () => "a column is there twice",
  no_name: () => "the name is missing",
  no_post: () => "the post is missing",
  too_long: (value) => `“${value.slice(0, 20)}…” is too long`,
  unreadable: () => "the text has characters that cannot be read",
  bad_number: (value) => `“${value}” is not a number between 0 and 60`,
  bad_need: (value) => `the minimum is more than what is needed (${value})`,
  bad_time: (value) => `“${value}” is neither a day (13/06/2027) nor a time (18:30)`,
  bad_away: (value) => `“${value}” is not a day, with or without hours (13/06/2027 18:00-23:00)`,
  bad_yes_no: (value) => `“${value}”: answer yes or no`,
  too_many_hours: () => "a shift lasts 16 hours at most",
  too_many_days: (value) => `the event lasts ${value} days at most`,
  too_many_lines: (value) => `too many lines (${value} at most)`,
  too_many_friends: () => "a group of friends has 6 people at most",
  team_too_large: () => "the team has more names than places",
  two_posts: (value) => `the post “${value}” has two places or two skills`,
  name_twice: (value) => `“${value}” is there twice`,
  unknown_name: (value) => `“${value}” is not in the other list, or is misspelt`,
  empty: () => "the list is empty",
};

export function problemText(problem: SheetProblem): string {
  const sheet = problem.sheet === "people" ? "Volunteers" : "Shifts";
  const text = PROBLEMS[problem.code]?.(problem.value) ?? "this line cannot be read";
  return `${sheet}, line ${problem.line}: ${text}.`;
}

/** Why somebody cannot take a shift, after a number of people. */
export const REASONS: Record<string, [one: string, several: string]> = {
  away: ["is away", "are away"],
  skill: ["does not have the skill", "do not have the skill"],
  refused: ["does not want this post", "do not want this post"],
  overlap: ["is busy elsewhere at this time", "are busy elsewhere at this time"],
  pause: ["would have no break", "would have no break"],
  rest: ["would not have enough rest at night", "would not have enough rest at night"],
  hours: ["would work too many hours that day", "would work too many hours that day"],
  friends: ["would be apart from their friends", "would be apart from their friends"],
};

export const RULES: Record<string, string> = {
  away: "away at this time",
  skill: "without the skill of the post",
  refused: "at a post that they refused",
  overlap: "at two posts at the same time",
  pause: "without a break between two shifts",
  rest: "without enough rest between two days",
  hours: "too many hours in a day",
  friends: "friends kept apart",
};

export function count(number: number, one: string, several = `${one}s`): string {
  return `${number} ${number > 1 ? several : one}`;
}

export function list(words: string[]): string {
  return words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
}
