// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { FileError, readMeterFile, stampOf } from "../../src/decalage/meter";
import { MINUTE } from "../../src/decalage/time";
import { xlsx } from "./workbook";

const utc = (text: string) => Date.parse(text);
const bytes = (text: string) => new TextEncoder().encode(text) as Uint8Array<ArrayBuffer>;
const csv = (...lines: string[]) => readMeterFile(bytes(lines.join("\r\n")));

/** The top of the workbooks of the site of Enedis, whose number is invented. */
const NOTICE = [["Les données de ce fichier sont destinées au titulaire."]];
const top = (kind: string, quantity: string) => [
  ["Compte Client", kind],
  ["Point Référence Mesure (PRM) : ", "30000000000000", "Grandeur physique : ", quantity],
];
const curve = (...rows: [string, string, string | number][]) =>
  xlsx([
    NOTICE,
    [
      ...top("Export des données de la courbe de charge", "Puissance moyenne soutirée"),
      [],
      ["Début", "Fin", "Valeur (en kW)"],
      ...rows,
    ],
  ]);

describe("the load curve of today", () => {
  it("turns the average power of half an hour into energy", async () => {
    const file = await readMeterFile(
      await curve(
        ["12/01/2026 00:00:00", "12/01/2026 00:30:00", 3],
        ["12/01/2026 00:30:00", "12/01/2026 01:00:00", 0.24],
      ),
    );

    expect(file.meter).toBe("30000000000000");
    expect(file.readings).toEqual([
      { start: utc("2026-01-11T23:00Z"), end: utc("2026-01-11T23:30Z"), wh: 1500 },
      { start: utc("2026-01-11T23:30Z"), end: utc("2026-01-12T00:00Z"), wh: 120 },
    ]);
  });

  it("counts what was not measured, and never takes it for zero", async () => {
    const file = await readMeterFile(
      await curve(
        ["12/01/2026 00:00:00", "12/01/2026 00:30:00", 1],
        ["12/01/2026 00:30:00", "12/01/2026 01:00:00", "NA"],
        ["12/01/2026 01:00:00", "12/01/2026 01:30:00", ""],
        ["12/01/2026 01:30:00", "12/01/2026 02:00:00", -4],
        ["12/01/2026 02:00:00", "12/01/2026 02:30:00", 0],
      ),
    );

    expect(file.missing).toBe(3);
    expect(file.readings.map(({ wh }) => wh)).toEqual([500, 0]);
  });

  it("tells apart the two hours of the night of October", async () => {
    const times = ["01:30", "02:00", "02:30", "02:00", "02:30", "03:00", "03:30"];
    const rows = times
      .slice(0, -1)
      .map((time, index): [string, string, number] => [
        `25/10/2026 ${time}:00`,
        `25/10/2026 ${times[index + 1]}:00`,
        index,
      ]);
    const file = await readMeterFile(await curve(...rows));

    expect(file.readings.map(({ start, wh }) => [start, wh])).toEqual(
      rows.map((_, index) => [utc("2026-10-24T23:30Z") + index * 30 * MINUTE, index * 500]),
    );
    expect(file.readings.every(({ start, end }) => end - start === 30 * MINUTE)).toBe(true);
  });

  it("keeps half an hour around the jump of March", async () => {
    const file = await readMeterFile(
      await curve(
        ["29/03/2026 01:00:00", "29/03/2026 01:30:00", 1],
        ["29/03/2026 01:30:00", "29/03/2026 03:00:00", 2],
        ["29/03/2026 03:00:00", "29/03/2026 03:30:00", 3],
      ),
    );

    expect(file.readings).toEqual([
      { start: utc("2026-03-29T00:00Z"), end: utc("2026-03-29T00:30Z"), wh: 500 },
      { start: utc("2026-03-29T00:30Z"), end: utc("2026-03-29T01:00Z"), wh: 1000 },
      { start: utc("2026-03-29T01:00Z"), end: utc("2026-03-29T01:30Z"), wh: 1500 },
    ]);
  });

  it("reads the dates that a spreadsheet wrote as numbers", () => {
    expect(stampOf("46034.020833333336")).toEqual({ date: "2026-01-12", minute: 30 });
  });
});

describe("the previous load curve", () => {
  const legacy = (...rows: string[]) =>
    csv(
      "Identifiant PRM;Type de donnees;Date de debut;Date de fin;Grandeur physique;Grandeur metier;Etape metier;Unite;Pas en minutes",
      "30000000000000;Courbe de charge;01/01/2025;02/01/2025;Energie active;Consommation;Comptage Brut;W;",
      "Horodate;Valeur",
      ...rows,
    );

  it("takes the time for the end of the interval, and the value for watts", async () => {
    const file = await legacy(
      "2025-01-01T00:30:00+01:00;400",
      "2025-01-01T01:00:00+01:00;600",
      "2025-01-01T01:30:00+01:00;",
    );

    expect(file.meter).toBe("30000000000000");
    expect(file.missing).toBe(1);
    expect(file.readings).toEqual([
      { start: utc("2024-12-31T23:00Z"), end: utc("2024-12-31T23:30Z"), wh: 200 },
      { start: utc("2024-12-31T23:30Z"), end: utc("2025-01-01T00:00Z"), wh: 300 },
    ]);
  });

  it("follows the offsets of the file through October", async () => {
    const file = await legacy(
      "2026-10-25T02:30:00+02:00;1",
      "2026-10-25T03:00:00+02:00;2",
      "2026-10-25T02:30:00+01:00;3",
    );

    expect(file.readings.map(({ end }) => end)).toEqual(
      ["00:30", "01:00", "01:30"].map((time) => utc(`2026-10-25T${time}Z`)),
    );
  });

  it("does not stretch a measure over a hole", async () => {
    const file = await legacy(
      ...["10:00", "10:30", "11:30", "12:00", "12:30"].map((time) => `2025-01-01 ${time}:00;1000`),
    );

    expect(file.readings.map(({ wh }) => wh)).toEqual([500, 500, 500, 500, 500]);
    expect(file.readings[2]!.start).toBe(utc("2025-01-01T10:00Z"));
  });

  it("follows a meter whose step changed", async () => {
    const hours = ["10:00", "11:00", "12:00", "13:00"].map((time) => `2025-01-01 ${time}:00;1000`);
    const halves = ["10:00", "10:30", "11:00", "11:30"].map((t) => `2025-01-02 ${t}:00;1000`);
    const file = await legacy(...hours, ...halves);

    expect(file.readings.map(({ wh }) => wh)).toEqual([
      ...Array(4).fill(1000),
      ...Array(4).fill(500),
    ]);
  });

  it("reads a file that starts with the newest line, through October", async () => {
    const times = ["03:30", "03:00", "02:30", "02:00", "02:30", "02:00", "01:30"];
    const file = await csv("Horodate,Valeur", ...times.map((time) => `2026-10-25 ${time},500`));

    expect(file.readings.map(({ end }) => end)).toEqual(
      times.map((_, index) => utc("2026-10-24T23:30Z") + index * 30 * MINUTE),
    );
  });
});

describe("the energy of each day", () => {
  it("is read in kWh", async () => {
    const sheet = [
      ...top("Export des données de l'énergie", "Energie active soutirée"),
      ["Date", "Valeur (en kWh)"],
      ["28/03/2026", 12.5],
      ["29/03/2026", "NA"],
    ];
    const file = await readMeterFile(await xlsx([NOTICE, sheet]));

    expect([...file.days]).toEqual([["2026-03-28", 12_500]]);
    expect(file.missing).toBe(1);
  });
});

describe("what is refused", () => {
  const start = "Début;Fin;Valeur (en kW)";
  it.each([
    ["unknown", ["bonjour"]],
    ["unknown", [""]],
    ["empty", [start]],
    ["empty", [start, "12/01/2026 00:00:00;12/01/2026 00:30:00;NA"]],
    ["unit", ["Début;Fin;Valeur (en kWh)", "12/01/2026 00:00;12/01/2026 00:30;1"]],
    ["unit", ["Date;Valeur (en kW)", "12/01/2026;1"]],
    ["step", ["Horodate;Valeur", "2026-01-12 00:00;1", "2026-01-13 00:00;1"]],
    ["production", ["Puissance injectée", start, "12/01/2026 00:00;12/01/2026 00:30;1"]],
  ])("%s: %j", async (problem, lines) => {
    await expect(csv(...lines)).rejects.toEqual(new FileError(problem as "unknown"));
  });

  it("a workbook that is not one", async () => {
    await expect(csv("PK")).rejects.toMatchObject({ problem: "unreadable" });
  });

  it("a date that does not exist", () => {
    expect(["30/02/2026", "2026-13-01", "25:00", "", "1"].map(stampOf)).toEqual(
      Array(5).fill(undefined),
    );
  });

  it("nothing else than the consumption, when the house also produces", async () => {
    const rows = (value: number) => [
      ["Début", "Fin", "Valeur (en kW)"],
      ["12/01/2026 00:00:00", "12/01/2026 00:30:00", value],
    ];
    const file = await readMeterFile(
      await xlsx([
        [["Puissance injectée"], ...rows(9)],
        [["Puissance soutirée"], ...rows(1)],
      ]),
    );

    expect(file.readings[0]!.wh).toBe(500);
  });
});

it("reads the accents of a file saved by an old spreadsheet", async () => {
  const text = "Début;Fin;Valeur (en kW)\n12/01/2026 00:00;12/01/2026 00:30;0,5";
  const latin = Uint8Array.from(text, (letter) => letter.charCodeAt(0));

  expect((await readMeterFile(latin)).readings[0]!.wh).toBe(250);
});
