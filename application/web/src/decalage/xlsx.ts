// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * Reads the sheets of an .xlsx file, in the browser and without a library: a zip of XML files.
 *
 * Only what the exports of a meter need: the text and the numbers of the cells. A formula or a
 * format is never read. Everything is bounded, a small file may hide a huge one.
 */

export type Sheet = string[][];

/** What a file may hold once it is open. */
export const MAX_OPEN_BYTES = 60_000_000;
const MAX_COLUMNS = 40;
const MAX_ROWS = 60_000;

export class UnreadableFile extends Error {}

/** Where each file of the archive is, from the directory at its end. */
function entriesOf(view: DataView): Map<string, { method: number; start: number; size: number }> {
  let end = view.byteLength - 22;
  const first = Math.max(0, end - 65_535);
  while (end >= first && view.getUint32(end, true) !== 0x06054b50) end -= 1;
  if (end < first) throw new UnreadableFile("not a zip");
  const count = view.getUint16(end + 10, true);
  let at = view.getUint32(end + 16, true);
  const entries = new Map<string, { method: number; start: number; size: number }>();
  for (let index = 0; index < count; index += 1) {
    if (view.getUint32(at, true) !== 0x02014b50) throw new UnreadableFile("broken directory");
    const method = view.getUint16(at + 10, true);
    const size = view.getUint32(at + 20, true);
    const [name, extra, comment] = [28, 30, 32].map((field) => view.getUint16(at + field, true));
    const header = view.getUint32(at + 42, true);
    const text = new Uint8Array(view.buffer, view.byteOffset + at + 46, name);
    const skipped = view.getUint16(header + 26, true) + view.getUint16(header + 28, true);
    entries.set(new TextDecoder().decode(text).replace(/^\//, ""), {
      method,
      start: header + 30 + skipped,
      size,
    });
    at += 46 + name! + extra! + comment!;
  }
  return entries;
}

/** Opens one file of the archive, and gives up as soon as it is larger than it may be. */
async function open(bytes: Uint8Array<ArrayBuffer>, method: number, budget: { left: number }) {
  if (method !== 0 && method !== 8) throw new UnreadableFile("unknown compression");
  let stream = new Response(bytes).body!;
  if (method === 8) stream = stream.pipeThrough(new DecompressionStream("deflate-raw"));
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let text = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return text + decoder.decode();
    budget.left -= value.byteLength;
    if (budget.left < 0) {
      await reader.cancel();
      throw new UnreadableFile("too large once open");
    }
    text += decoder.decode(value, { stream: true });
  }
}

function parse(xml: string): Document {
  const document = new DOMParser().parseFromString(xml, "application/xml");
  if (document.getElementsByTagName("parsererror").length) throw new UnreadableFile("broken xml");
  return document;
}

/** The text of an element, without the phonetic notes that some languages add. */
function textOf(element: Element): string {
  return [...element.getElementsByTagNameNS("*", "t")]
    .filter((node) => node.parentElement?.localName !== "rPh")
    .map((node) => node.textContent)
    .join("");
}

/** A column from its letters: A is 0, AA is 26. */
function columnOf(reference: string): number {
  let column = 0;
  for (const letter of /^[A-Z]*/.exec(reference)![0]) {
    column = column * 26 + letter.charCodeAt(0) - 64;
  }
  return column - 1;
}

function sheetOf(document: Document, shared: string[]): Sheet {
  const rows: Sheet = [];
  for (const row of document.getElementsByTagNameNS("*", "row")) {
    if (rows.length >= MAX_ROWS) throw new UnreadableFile("too many rows");
    const cells: string[] = [];
    let next = 0;
    for (const cell of row.getElementsByTagNameNS("*", "c")) {
      const reference = cell.getAttribute("r");
      const column = reference ? columnOf(reference) : next;
      next = column + 1;
      if (column < 0 || column >= MAX_COLUMNS) continue;
      const value = cell.getElementsByTagNameNS("*", "v")[0]?.textContent ?? "";
      const type = cell.getAttribute("t");
      while (cells.length < column) cells.push("");
      cells[column] =
        type === "s" ? (shared[Number(value)] ?? "") : type === "inlineStr" ? textOf(cell) : value;
    }
    rows.push(cells);
  }
  return rows;
}

export function isXlsx(bytes: Uint8Array): boolean {
  return bytes[0] === 0x50 && bytes[1] === 0x4b;
}

export async function readXlsx(bytes: Uint8Array<ArrayBuffer>): Promise<Sheet[]> {
  try {
    const entries = entriesOf(new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength));
    const budget = { left: MAX_OPEN_BYTES };
    const read = async (name: string) => {
      const entry = entries.get(name);
      if (!entry) return undefined;
      const part = bytes.subarray(entry.start, entry.start + entry.size);
      return parse(await open(part, entry.method, budget));
    };
    const strings = await read("xl/sharedStrings.xml");
    const shared = strings ? [...strings.getElementsByTagNameNS("*", "si")].map(textOf) : [];
    const sheets = [];
    for (const name of [...entries.keys()].sort()) {
      if (/^xl\/worksheets\/[^/]+\.xml$/.test(name)) {
        sheets.push(sheetOf((await read(name))!, shared));
      }
    }
    return sheets;
  } catch (error) {
    if (error instanceof UnreadableFile) throw error;
    // An offset out of the file, or a compression that stops in the middle.
    throw new UnreadableFile("broken file");
  }
}
