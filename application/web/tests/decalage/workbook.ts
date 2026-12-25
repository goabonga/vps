// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Makes small .xlsx files, as the ones of a meter. */

type Cell = string | number;

/** Little-endian numbers, each with its size in bytes. */
function numbers(...fields: (readonly [value: number, size: 2 | 4])[]): Uint8Array {
  const bytes = new DataView(new ArrayBuffer(fields.reduce((sum, [, size]) => sum + size, 0)));
  let at = 0;
  for (const [value, size] of fields) {
    if (size === 2) bytes.setUint16(at, value, true);
    else bytes.setUint32(at, value, true);
    at += size;
  }
  return new Uint8Array(bytes.buffer);
}

const join = async (parts: Uint8Array[]) =>
  new Uint8Array(await new Blob(parts as BlobPart[]).arrayBuffer());

/** The checksums are left empty: the reader does not look at them. */
export async function zip(files: Record<string, string>, compress = true) {
  const parts: Uint8Array[] = [];
  const directory: Uint8Array[] = [];
  let offset = 0;
  for (const [title, text] of Object.entries(files)) {
    const name = new TextEncoder().encode(title);
    let stream = new Response(text).body!;
    if (compress) stream = stream.pipeThrough(new CompressionStream("deflate-raw"));
    const stored = new Uint8Array(await new Response(stream).arrayBuffer());
    const common = numbers(
      ...([
        [20, 2],
        [0, 2],
        [compress ? 8 : 0, 2],
        [0, 4],
        [0, 4],
      ] as const),
      ...([
        [stored.length, 4],
        [text.length, 4],
        [name.length, 2],
        [0, 2],
      ] as const),
    );
    parts.push(numbers([0x04034b50, 4]), common, name, stored);
    directory.push(numbers([0x02014b50, 4], [20, 2]), common);
    directory.push(numbers([0, 2], [0, 2], [0, 2], [0, 4], [offset, 4]), name);
    offset += 30 + name.length + stored.length;
  }
  const count = Object.keys(files).length;
  const size = directory.reduce((sum, part) => sum + part.length, 0);
  const end = numbers([0x06054b50, 4], [0, 4], [count, 2], [count, 2], [size, 4], [offset, 4]);
  return join([...parts, ...directory, end, numbers([0, 2])]);
}

const escape = (text: string) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;");

/** The texts are shared between the cells, as the tools that write these files do. */
export async function xlsx(sheets: Cell[][][], compress = true) {
  const shared: string[] = [];
  const files: Record<string, string> = {};
  sheets.forEach((rows, index) => {
    const body = rows.map((cells, row) => {
      const written = cells.map((cell, column) => {
        const reference = `${String.fromCharCode(65 + column)}${row + 1}`;
        if (cell === "") return "";
        if (typeof cell === "number") return `<c r="${reference}"><v>${cell}</v></c>`;
        if (!shared.includes(cell)) shared.push(cell);
        return `<c r="${reference}" t="s"><v>${shared.indexOf(cell)}</v></c>`;
      });
      return `<row r="${row + 1}">${written.join("")}</row>`;
    });
    files[`xl/worksheets/sheet${index + 1}.xml`] =
      `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${body.join("")}</sheetData></worksheet>`;
  });
  const texts = shared.map((text) => `<si><t>${escape(text)}</t></si>`).join("");
  files["xl/sharedStrings.xml"] =
    `<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">${texts}</sst>`;
  return zip(files, compress);
}
