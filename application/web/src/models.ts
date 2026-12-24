// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Model, Task } from "./api";
import { credits } from "./format";

/** What a model does, in the words of somebody who looks for one. */
export const TASKS: Record<Task, string> = {
  chat: "Chat and code",
  embeddings: "Embeddings",
  rerank: "Order documents",
  transcription: "Speech to text",
  speech: "Text to speech",
  generation: "Make a picture",
  edit: "Change a picture",
  pipeline: "Classify, find, translate",
  images: "Retouch a photograph",
};

export const MACHINES: Record<Model["inference"]["machine"], string> = {
  ready: "Ready",
  starting: "Starting",
  asleep: "Asleep",
  stopping: "Asleep",
  "on request": "On request",
  unavailable: "Unavailable",
};

export const REASONS = {
  license: "Its licence forbids some uses: the seller has not accepted it yet.",
  terms: "Its author asks for an agreement that the seller has not signed yet.",
  data: "It learned from data whose rights are not clear: the seller has not accepted it yet.",
};

export const SIZES: Record<string, [string, number, number]> = {
  small: ["Small, up to 1 GB", 0, 1000],
  medium: ["Medium, 1 to 5 GB", 1000, 5000],
  large: ["Large, over 5 GB", 5000, Infinity],
};

export interface Filters {
  text: string;
  task: string;
  size: string;
  license: string;
  state: string;
}

export const NO_FILTER: Filters = { text: "", task: "", size: "", license: "", state: "" };

/** Whether it can be called now, even if its machine sleeps. */
export function isOpen({ inference: it }: Model): boolean {
  return it.machine !== "on request" && it.machine !== "unavailable";
}

export function filtered(models: Model[], wanted: Filters): Model[] {
  const words = wanted.text.toLowerCase().split(/\s+/).filter(Boolean);
  const [, from, to] = SIZES[wanted.size] ?? ["", 0, Infinity];
  return models.filter((model) => {
    const it = model.inference;
    const said = [model.id, it.title, it.repository, TASKS[it.task], it.pipeline, ...it.abilities]
      .join(" ")
      .toLowerCase();
    return (
      words.every((word) => said.includes(word)) &&
      (!wanted.task || it.task === wanted.task) &&
      (!wanted.license || it.license === wanted.license) &&
      (!wanted.state ||
        (wanted.state === "open"
          ? isOpen(model)
          : wanted.state === "tried"
            ? it.tried !== null
            : it.machine === wanted.state)) &&
      it.megabytes >= from &&
      it.megabytes < to
    );
  });
}

export function weight(megabytes: number): string {
  return megabytes >= 1000 ? `${(megabytes / 1000).toFixed(1)} GB` : `${megabytes} MB`;
}

export function price({ inference: it }: Model): string {
  const per = /^1000/.test(it.per) ? it.per : `a ${it.per}`;
  return `${credits(it.credits)} for ${per}`;
}

/** What a first request costs in time, as far as somebody measured it. */
export function wake({ inference: it }: Model): string {
  const time =
    it.start_seconds === null
      ? "It takes a minute or more: nobody measured it yet."
      : `The last start took ${it.start_seconds} s.`;
  return it.start_credits
    ? `${time} It costs ${credits(it.start_credits)} credits to the one who wakes it.`
    : time;
}
