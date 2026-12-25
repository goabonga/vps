// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// The route as a Markdown checklist, to keep in a repository or in an issue.

import type { Found } from "./compose";
import { warnings, tasksOf } from "./tasks";
import { day, texts } from "./texts";
import type { Known, Plan, Step } from "./types";

/** How the tag of a step is said. */
export function tagTitle(step: Step, found: Found): string {
  if (step.new_tag === null) {
    return texts.tagUnknown(step.to);
  }
  return step.new_tag === found.tag ? texts.tagSame(found.tag) : texts.tagTitle(step.new_tag);
}

/** What to know about the change of a tag. */
export function tagText(step: Step, found: Found): string {
  if (step.new_tag === null) {
    return texts.tagUnknownText;
  }
  return step.new_tag === found.tag ? texts.tagText : `${texts.tagText} ${texts.tagCheck}`;
}

export function nameOf(service: string, catalogue: Known[]): string {
  return catalogue.find(({ provides, id }) => (provides ?? id) === service)?.name ?? service;
}

export function toMarkdown(
  plan: Plan,
  services: Found[],
  done: ReadonlySet<string>,
  catalogue: Known[],
): string {
  const lines = [`# ${texts.route}`, ""];
  plan.services.forEach((service, index) => {
    const { name, documented_from } = services[index].known;
    const versions = [service.version ?? services[index].tag, service.target]
      .filter(Boolean)
      .join(" → ");
    lines.push(`- **${name}** ${versions} (${texts.statuses[service.status]})`);
    const note = texts.explain(service.status, name, documented_from);
    if (note) {
      lines.push(`  ${note}`);
    }
    if (service.unread.length > 0 && service.target) {
      lines.push(`  ${texts.unread(name, service.unread.join(", "), service.target)}`);
    }
  });
  plan.steps.forEach((step, index) => {
    const found = services[step.service];
    lines.push("", `## ${index + 1}. ${found.known.name} ${step.start} → ${step.to}`, "");
    if (step.conflict) {
      lines.push(`> ${texts.conflict}`, "");
    }
    for (const reason of step.reasons) {
      const condition = reason.condition ? ` ${reason.condition}` : "";
      const why = reason.why ? ` ${texts.interpreted}: ${reason.why}` : "";
      lines.push(`${reason.text}${condition}${why} <${reason.source}>`, "");
    }
    for (const need of warnings(step)) {
      const name = nameOf(need.rule.service, catalogue);
      lines.push(`> ${texts.needs(need, name)} <${need.rule.source}>`, "");
    }
    for (const task of tasksOf(step, found)) {
      const title =
        task.title ?? (task.phase === "backup" ? texts.backupTitle : tagTitle(step, found));
      lines.push(`- [${done.has(task.id) ? "x" : " "}] **${title}**`);
      const text = [task.condition, task.evidence ? task.text : tagText(step, found)]
        .filter(Boolean)
        .join(" ");
      if (text) {
        lines.push(`  ${text}`);
      }
      for (const variable of task.variables) {
        const names = [variable.old, variable.new].map((name) => name && `\`${name}\``);
        const [old, renamed] = names;
        const said =
          old && renamed
            ? `${old} → ${renamed}`
            : old
              ? `${old}: ${texts.variableGone}`
              : `${renamed}: ${texts.variableNew}`;
        lines.push(`  - ${said}`);
      }
      if (task.command) {
        lines.push("", "  ```sh", `  ${task.command}`, "  ```", "");
      }
      if (task.evidence) {
        const { source, verified_on } = task.evidence;
        lines.push(`  ${texts.source} <${source}> (${texts.verified(day(verified_on))})`);
      }
    }
  });
  return `${lines
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trimEnd()}\n`;
}
