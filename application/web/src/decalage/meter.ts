// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * Reads the files of a French electricity meter. Three layouts are known, by the names of their
 * columns:
 *
 * - "Début", "Fin", "Valeur (en kW)": the load curve that the site of Enedis gives today, at most
 *   seven days in a file, as a workbook;
 * - "Horodate", "Valeur": the load curve that it gave before, in one file. The time is the end of
 *   the interval, and the value is in watts;
 * - "Date", "Valeur (en kWh)": the energy of each day, for as long as a year in a file.
 *
 * A load curve holds the average power of each interval. The energy is this power multiplied by
 * the length of the interval: 3 kW during half an hour are 1.5 kWh.
 */

import { MINUTE, instantsOf } from "./time";
import { type Sheet, UnreadableFile, isXlsx, readXlsx } from "./xlsx";

/** The energy of an interval, in Wh. */
export interface Reading {
  start: number;
  end: number;
  wh: number;
}

export interface MeterFile {
  /** The number of the meter, only to refuse a mix. It is never shown nor sent. */
  meter: string;
  readings: Reading[];
  /** The energy of whole days, in Wh. */
  days: Map<string, number>;
  /** The lines that say that nothing was measured, or that hold an impossible value. */
  missing: number;
}

export type FileProblem =
  | "unreadable"
  | "unknown"
  | "production"
  | "unit"
  | "step"
  | "empty"
  | "too_large"
  | "too_many"
  | "several_meters";

export class FileError extends Error {
  constructor(
    readonly problem: FileProblem,
    readonly file = "",
  ) {
    super(problem);
  }
}

export const MAX_FILE_BYTES = 8_000_000;
/** The lengths of interval that a meter may record, in minutes. */
const STEPS = [5, 10, 15, 20, 30, 60];
/** Nobody at home has more: 36 kVA is the largest contract, and a meter cuts above. */
const MAX_WATTS = 60_000;

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();

function numberOf(text: string): number {
  const value = text.replace(/[\s\u202f]/g, "").replace(",", ".");
  return /^-?\d+(\.\d+)?(e-?\d+)?$/i.test(value) ? Number(value) : NaN;
}

interface Stamp {
  date: string;
  minute: number;
  /** When the file tells its offset from UTC. */
  instant?: number;
}

/** A real date of the calendar, written as 2026-10-25. */
function dateOf(year: string, month: string, day: string): string | undefined {
  const text = `${year}-${month}-${day}`;
  const parsed = Date.parse(`${text}T00:00:00Z`);
  return Number.isNaN(parsed) || new Date(parsed).toISOString().slice(0, 10) !== text
    ? undefined
    : text;
}

/** A spreadsheet counts the days since the 30th of December 1899. */
function serialOf(text: string): Stamp | undefined {
  const value = numberOf(text);
  if (!(value > 36_526 && value < 73_051)) return undefined;
  const minutes = Math.round(value * 1440);
  const date = new Date(Date.UTC(1899, 11, 30) + minutes * MINUTE);
  return { date: date.toISOString().slice(0, 10), minute: minutes % 1440 };
}

export function stampOf(text: string): Stamp | undefined {
  const value = text.trim();
  const time = String.raw`(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?`;
  const french = new RegExp(String.raw`^(\d{2})/(\d{2})/(\d{4})${time}$`).exec(value);
  const iso = new RegExp(String.raw`^(\d{4})-(\d{2})-(\d{2})${time}(Z|[+-]\d{2}:?\d{2})?$`).exec(
    value,
  );
  const found = french ? [french[3], french[2], french[1], french[4], french[5]] : iso?.slice(1, 6);
  if (!found) return serialOf(value);
  const date = dateOf(found[0]!, found[1]!, found[2]!);
  const minute = Number(found[3] ?? 0) * 60 + Number(found[4] ?? 0);
  if (!date || minute > 1440 || Number(found[4] ?? 0) > 59) return undefined;
  const zone = iso?.[6];
  if (!zone) return { date, minute };
  const offset =
    zone === "Z"
      ? 0
      : (zone[0] === "-" ? -1 : 1) * (Number(zone.slice(1, 3)) * 60 + Number(zone.slice(-2)));
  const instant = Date.parse(`${date}T00:00:00Z`) + (minute - offset) * MINUTE;
  return { date, minute, instant };
}

/**
 * Gives its instant to each time, in the order of the file. The clock shows the hour of 2:00 twice
 * on a night of October: the second time is the one that comes after.
 */
function clock(): (stamp: Stamp) => number {
  let last = -Infinity;
  return ({ date, minute, instant }) => {
    const candidates = instant === undefined ? instantsOf(date, minute) : [instant];
    last = candidates.find((candidate) => candidate > last) ?? candidates[0]!;
    return last;
  };
}

function mostCommon(values: number[]): number | undefined {
  const counts = new Map<number, number>();
  for (const value of values) counts.set(value, (counts.get(value) ?? 0) + 1);
  return [...counts].sort((one, other) => other[1] - one[1] || one[0] - other[0])[0]?.[0];
}

const unitIn = (label: string) => /^valeur \(en (k?wh?)\)$/.exec(label)?.[1];

/** The watts of a unit of power, and nothing for another unit. */
function wattsOf(unit: string): number {
  if (unit === "w") return 1;
  if (unit === "kw") return 1000;
  throw new FileError("unit");
}

type Row = { stamps: (Stamp | undefined)[]; value: number };

/** The same rows from the oldest one, when the file starts with the newest. */
function oldestFirst(rows: Row[]): Row[] {
  const [first, last] = [rows[0]?.stamps[0], rows.at(-1)?.stamps[0]];
  const key = (stamp: Stamp) => `${stamp.date} ${String(stamp.minute).padStart(4, "0")}`;
  return first && last && key(first) > key(last) ? rows.reverse() : rows;
}

/** Adds the energy of an interval, unless its power is impossible. */
function measure(file: MeterFile, start: number, minutes: number, watts: number) {
  if (!(watts >= 0 && watts <= MAX_WATTS)) {
    file.missing += 1;
    return;
  }
  file.readings.push({ start, end: start + minutes * MINUTE, wh: (watts * minutes) / 60 });
}

/** The load curve of today: each line has a start and an end. */
function readIntervals(rows: Row[], watts: number, file: MeterFile) {
  const instant = clock();
  const intervals = rows.map(({ stamps: [start, end], value }) => {
    const from = instant(start!);
    // The clock may have changed in between: the first end after the start is the good one.
    const ends = end?.instant === undefined ? instantsOf(end!.date, end!.minute) : [end!.instant];
    const until = ends.find((candidate) => candidate > from) ?? NaN;
    return { from, minutes: (until - from) / MINUTE, value };
  });
  const step = mostCommon(intervals.map(({ minutes }) => minutes).filter((m) => STEPS.includes(m)));
  if (!step) throw new FileError("step");
  for (const { from, minutes, value } of intervals) {
    measure(file, from, STEPS.includes(minutes) ? minutes : step, value * watts);
  }
}

/** The previous load curve: each line has the end of its interval. */
function readEnds(rows: Row[], watts: number, file: MeterFile) {
  const instant = clock();
  const ends = rows.map(({ stamps: [stamp], value }) => ({ end: instant(stamp!), value }));
  // A meter may have changed its step on the way, so each day has its own. A longer interval than
  // the others of the day is a hole, not a long measure.
  const day = ({ end }: { end: number }) => Math.floor(end / (24 * 60 * MINUTE));
  const gaps = new Map<number, number[]>();
  const all: number[] = [];
  ends.forEach((one, index) => {
    const gap = index ? (one.end - ends[index - 1]!.end) / MINUTE : 0;
    if (!STEPS.includes(gap)) return;
    all.push(gap);
    gaps.set(day(one), [...(gaps.get(day(one)) ?? []), gap]);
  });
  const usual = mostCommon(all);
  if (!usual) throw new FileError("step");
  const steps = new Map([...gaps].map(([key, values]) => [key, mostCommon(values)!]));
  for (const one of ends) {
    const step = steps.get(day(one)) ?? usual;
    measure(file, one.end - step * MINUTE, step, one.value * watts);
  }
}

function readDays(rows: Row[], file: MeterFile, wattHours: number) {
  for (const { stamps, value } of rows) {
    const wh = value * wattHours;
    if (wh >= 0 && wh <= MAX_WATTS * 25) file.days.set(stamps[0]!.date, wh);
    else file.missing += 1;
  }
}

/** Reads a sheet, or gives nothing when it has none of the known tables. */
function readSheet(sheet: Sheet): MeterFile | undefined {
  for (const [index, cells] of sheet.slice(0, 60).entries()) {
    const labels = cells.map(plain);
    const value = labels.findIndex((label) => label === "valeur" || unitIn(label));
    if (value < 0) continue;
    const column = (name: string) => labels.indexOf(name);
    const [start, end, stamp, date] = ["debut", "fin", "horodate", "date"].map(column);
    const columns = start! >= 0 && end! >= 0 ? [start!, end!] : [stamp! >= 0 ? stamp! : date!];
    if (columns[0]! < 0) continue;

    const above = sheet.slice(0, index).map((row) => row.map(plain));
    const words = above.flat().join(" | ");
    if (/injecte|production/.test(words) && !/soutire|consommation/.test(words)) {
      throw new FileError("production");
    }
    const file: MeterFile = { meter: "", readings: [], days: new Map(), missing: 0 };
    file.meter = above.flat().find((cell) => /^\d{14}$/.test(cell)) ?? "";
    const rows: Row[] = [];
    for (const line of sheet.slice(index + 1)) {
      if (line.every((cell) => !cell.trim())) continue;
      const stamps = columns.map((at) => stampOf(line[at] ?? ""));
      if (stamps.some((one) => !one)) file.missing += 1;
      else rows.push({ stamps, value: numberOf(line[value] ?? "") });
    }
    oldestFirst(rows);
    if (!rows.length) throw new FileError("empty");

    // The previous files give their unit in a table above.
    const row = above.findIndex((one) => one.includes("unite"));
    const written = row >= 0 ? above[row + 1]?.[above[row]!.indexOf("unite")] : "";
    const unit = unitIn(labels[value]!) ?? (written || "w");
    if (columns.length === 2) readIntervals(rows, wattsOf(unit), file);
    else if (stamp! >= 0) readEnds(rows, wattsOf(unit), file);
    else if (unit === "kwh" || unit === "wh") readDays(rows, file, unit === "kwh" ? 1000 : 1);
    else throw new FileError("unit");
    if (!file.readings.length && !file.days.size) throw new FileError("empty");
    return file;
  }
  return undefined;
}

function decode(bytes: Uint8Array): string {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

/** A text file whose cells are separated by the character that its lines use the most. */
export function csvOf(text: string): Sheet {
  const lines = text.split(/\r\n|\r|\n/);
  const start = lines.slice(0, 20).join("");
  const separator = [";", "\t", ","]
    .map((one) => [one, start.split(one).length] as const)
    .sort((one, other) => other[1] - one[1])[0]![0];
  return lines.map((line) =>
    line.split(separator).map((cell) => cell.trim().replace(/^"(.*)"$/, "$1")),
  );
}

/** Reads one file. Nothing leaves the browser. */
export async function readMeterFile(bytes: Uint8Array<ArrayBuffer>): Promise<MeterFile> {
  if (bytes.length > MAX_FILE_BYTES) throw new FileError("too_large");
  let sheets: Sheet[];
  try {
    sheets = isXlsx(bytes) ? await readXlsx(bytes) : [csvOf(decode(bytes))];
  } catch (error) {
    if (error instanceof UnreadableFile) throw new FileError("unreadable");
    throw error;
  }
  let refused: FileError | undefined;
  for (const sheet of sheets) {
    try {
      const file = readSheet(sheet);
      if (file) return file;
    } catch (error) {
      // A house that also produces has a sheet for each: the other one may be the good one.
      if (!(error instanceof FileError)) throw error;
      refused ??= error;
    }
  }
  throw refused ?? new FileError("unknown");
}
