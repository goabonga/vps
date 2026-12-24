// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Reads the actions that a workflow file uses. The file never leaves the browser. */

export interface Use {
  /** Position of the line in the file, from 0. */
  line: number;
  /** What follows `uses:`, without its quotes. */
  value: string;
  /** owner/repository, empty for what is not on GitHub: a local path or an image. */
  action: string;
  /** What follows the @: a tag, a branch or a commit. */
  reference: string;
  /** What the comment at the end of the line says. */
  comment: string;
}

const USES =
  /(?:^|[\s{,-])["']?uses["']?\s*:\s*(?:"([^"]*)"|'([^']*)'|([^\s,}#"']+))(?:.*?\s#\s*(.*))?/;
const REPOSITORY = /^([A-Za-z0-9-]+\/[A-Za-z0-9._-]+)(?:\/[^@]*)?@(.+)$/;
/** The start of a text of several lines, such as `run: |`. */
const BLOCK = /^(\s*(?:-\s+)*)(?:["']?[\w-]+["']?\s*:\s*)?[|>][+-]?\d?[+-]?\s*(?:#.*)?$/;
export const COMMIT = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/i;

export function readWorkflow(text: string): Use[] {
  const uses: Use[] = [];
  let block = -1;
  for (const [line, content] of text.split(/\r?\n/).entries()) {
    const indent = content.search(/\S/);
    if (indent < 0) {
      continue;
    }
    // A script that holds "uses:" uses nothing.
    if (block >= 0 && indent > block) {
      continue;
    }
    block = -1;
    const start = BLOCK.exec(content);
    if (start) {
      block = start[1]?.length ?? 0;
      continue;
    }
    const match = content.trimStart().startsWith("#") ? null : USES.exec(content);
    if (match) {
      const value = (match[1] ?? match[2] ?? match[3] ?? "").trim();
      const repository = REPOSITORY.exec(value);
      uses.push({
        line,
        value,
        action: repository?.[1] ?? "",
        reference: repository?.[2] ?? "",
        comment: (match[4] ?? "").trim(),
      });
    }
  }
  return uses;
}

/** A line with a commit in place of the tag, that it keeps in a comment. */
export function pinLine(content: string, use: Use, commit: string, version: string): string {
  const pinned = use.value.slice(0, use.value.length - use.reference.length) + commit;
  const at = content.indexOf(use.value) + use.value.length;
  const quote = /^["']/.exec(content.slice(at))?.[0] ?? "";
  const rest = content.slice(at + quote.length);
  const line = content.slice(0, at - use.value.length) + pinned + quote;
  // The rest of { uses: a/b@v1, with: ... } must stay out of the comment.
  return rest.trim() && !rest.trim().startsWith("#") ? `${line}${rest}` : `${line} # ${version}`;
}

/** The file with the commits of some of its lines. */
export function pinWorkflow(
  text: string,
  pins: Map<Use, { commit: string; version: string }>,
): string {
  const lines = text.split("\n");
  for (const [use, { commit, version }] of pins) {
    const content = lines[use.line] ?? "";
    const end = content.endsWith("\r") ? "\r" : "";
    lines[use.line] =
      pinLine(content.slice(0, content.length - end.length), use, commit, version) + end;
  }
  return lines.join("\n");
}
