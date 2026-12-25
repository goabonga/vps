// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import { clashes } from "../src/clashes";
import type { Change } from "../src/client";
import { consequences } from "../src/consequences";
import { correct, putChange, removeLine } from "../src/edit";
import { tasksOf } from "../src/tasks";
import { Names, reason } from "../src/words";
import { piece, planting, view } from "./example";

const { plan, result } = view();
const names = new Names(plan.lines, result);
const late: Change = {
  kind: "late",
  id: "y",
  line: "c",
  rank: 1,
  planned: "2027-05-03",
  weeks: 2,
};

describe("the changes of a plan", () => {
  it("take away what happened to a vegetable with the vegetable", () => {
    const next = removeLine(plan, "c");
    expect(next.lines.map((line) => line.id)).toEqual(["l"]);
    expect(next.changes).toEqual([]);
  });

  it("keep one delay for a planting, and its loss beside", () => {
    const next = putChange(putChange(plan, late), { ...late, id: "z", weeks: 3 });
    expect(next.changes.map((one) => one.id)).toEqual(["x", "z"]);
  });

  it("add each new sowing to the ones before", () => {
    const resow = { kind: "resow", line: "c", planned: "2027-07-05", quarters: 1 } as const;
    const next = putChange(putChange(plan, { ...resow, id: "1" }), { ...resow, id: "2" });
    expect(next.changes).toHaveLength(3);
  });

  it("correct an assumption without losing the others", () => {
    const next = correct(correct(plan, "c", { days: 80 }), "c", { hold: 3 });
    expect(next.lines[0]?.custom).toEqual({ days: 80, hold: 3 });
    expect(plan.lines[0]?.custom).toEqual({});
  });
});

describe("the consequences of an accident", () => {
  it("are the baskets that were planned and that it empties", () => {
    expect(consequences(result, "c-1")).toEqual([{ line: "c", weeks: ["2027-08-09"] }]);
    expect(consequences(result, "l-1")).toEqual([]);
  });
});

describe("the beds booked twice", () => {
  it("are told once for the same two plantings", () => {
    const waiting = { planting: "l-1", by: "c-1", start: "2027-05-31" };
    const found = clashes([
      piece({}),
      piece({ ...waiting, bed: "1" }),
      piece({ ...waiting, bed: "2" }),
      piece({ ...waiting, bed: "3", state: "no_room" }),
    ]);
    expect(found.map(({ beds, refused }) => [beds, refused])).toEqual([
      [["1", "2"], false],
      [["3"], true],
    ]);
  });
});

describe("the tasks", () => {
  it("follow what really happens on the beds", () => {
    const told = tasksOf(result, names).map((one) => [one.week, one.kind, one.planting.key]);
    expect(told).toEqual([
      ["2027-04-05", "nursery", "l-1"],
      ["2027-05-03", "sow", "c-1"],
      ["2027-05-31", "plant", "l-1"],
      ["2027-08-02", "harvest", "c-1"],
      ["2027-08-02", "harvest", "l-1"],
    ]);
  });

  it("do not harvest what is lost, nor sow what has no room", () => {
    const lost = { ...result, plantings: [planting({ lost: 100 })] };
    expect(tasksOf(lost, names).map((one) => one.kind)).toEqual(["sow"]);
    const refused = { ...lost, actual: [piece({ state: "no_room" })] };
    expect(tasksOf(refused, names)).toEqual([]);
  });
});

describe("the reasons", () => {
  it.each([
    [{ kind: "early", nearest: "2027-05-17" }, "W20 (17 May)"],
    [{ kind: "season", nearest: "2027-10-18" }, "W42 (18 Oct)"],
    [{ kind: "late", planting: "c-1" }, "Carrots no. 1: sown late."],
    [{ kind: "lost", planting: "c-1" }, "Carrots no. 1: crop lost."],
    [{ kind: "bed", planting: "l-1", by: "c-1" }, "still taken by Carrots no. 1"],
    [{ kind: "too_late", planting: "l-1" }, "last safe date is over"],
    [{ kind: "room", planting: "l-1" }, "not enough beds"],
  ] as const)("say %j in words", (cause, words) => expect(reason(cause, names)).toContain(words));
});
