// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { MAX_OPEN_BYTES, UnreadableFile, isXlsx, readXlsx } from "../../src/decalage/xlsx";
import { xlsx, zip } from "./workbook";

describe("readXlsx", () => {
  it.each([true, false])("reads the texts and the numbers (compressed: %s)", async (compress) => {
    const file = await xlsx(
      [[["Notice"]], [["Début", "Fin", "A & <B>"], [], ["x", "", 0.42]]],
      compress,
    );

    expect(isXlsx(file)).toBe(true);
    expect(await readXlsx(file)).toEqual([
      [["Notice"]],
      [["Début", "Fin", "A & <B>"], [], ["x", "", "0.42"]],
    ]);
  });

  it("reads the texts written in the cells, in several pieces", async () => {
    const cell = '<c r="B1" t="inlineStr"><is><r><t>en </t></r><r><t>kW</t></r></is></c>';
    const file = await zip({
      "xl/worksheets/sheet1.xml": `<worksheet><sheetData><row>${cell}</row></sheetData></worksheet>`,
    });

    expect(await readXlsx(file)).toEqual([[["", "en kW"]]]);
  });

  it("stops before a small file fills the memory", async () => {
    const file = await zip({ "xl/worksheets/sheet1.xml": " ".repeat(MAX_OPEN_BYTES + 1) });

    expect(file.length).toBeLessThan(100_000);
    await expect(readXlsx(file)).rejects.toThrow("too large once open");
  });

  it("refuses what is not a workbook, or only half of one", async () => {
    const whole = await xlsx([[["a".repeat(500)]]]);
    const files = [
      new Uint8Array(0),
      new Uint8Array([0x50, 0x4b, 3, 4]),
      whole.slice(0, whole.length - 30),
      whole.slice(40),
      await zip({ "xl/worksheets/sheet1.xml": "<worksheet>" }),
    ];

    for (const file of files) {
      await expect(readXlsx(file)).rejects.toThrow(UnreadableFile);
    }
  });
});
