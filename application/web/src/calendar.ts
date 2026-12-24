// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Notice } from "./client";

function escaped(text: string): string {
  return text.replace(/[\\;,]/g, "\\$&").replace(/\r?\n/g, "\\n");
}

/** A line of a calendar holds 75 bytes: the next ones start with a space. */
function folded(line: string): string {
  const parts: string[] = [];
  let part = "";
  let size = 0;
  for (const letter of line) {
    const bytes = new TextEncoder().encode(letter).length;
    if (size + bytes > 73) {
      parts.push(part);
      part = "";
      size = 0;
    }
    part += letter;
    size += bytes;
  }
  return [...parts, part].join("\r\n ");
}

function stamp(moment: Date): string {
  return moment.toISOString().replace(/[-:]|\.\d{3}/g, "");
}

/** The deadline of a notice, with a reminder two days before. */
export function calendarOf(notice: Notice, now = new Date()): string {
  const end = new Date(notice.deadline);
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Veillee//EN",
    "BEGIN:VEVENT",
    `UID:${notice.id}@veillee`,
    `DTSTAMP:${stamp(now)}`,
    `DTSTART:${stamp(new Date(end.getTime() - 3600_000))}`,
    `DTEND:${stamp(end)}`,
    `SUMMARY:${escaped(`Deadline: ${notice.title}`)}`,
    `DESCRIPTION:${escaped(`${notice.buyer}\nNotice ${notice.id}\n${officialOf(notice)}`)}`,
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "DESCRIPTION:Deadline in two days",
    "TRIGGER:-P2D",
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
  ]
    .map(folded)
    .join("\r\n");
}

export function officialOf(notice: Notice): string {
  return `https://www.boamp.fr/pages/avis/?q=idweb:${notice.id}`;
}

export function download(notice: Notice): void {
  const url = URL.createObjectURL(new Blob([calendarOf(notice)], { type: "text/calendar" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `deadline-${notice.id}.ics`;
  link.click();
  URL.revokeObjectURL(url);
}
