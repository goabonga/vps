// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Keeps of a report what the api reads. The rest never leaves this computer, and it is most of it. */

type Json = Record<string, unknown>;

const isObject = (value: unknown): value is Json =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const list = (value: unknown): Json[] => (Array.isArray(value) ? value.filter(isObject) : []);

function slimAxe(report: Json): Json {
  const results = (name: string, nodes: boolean, facts: string[]) =>
    list(report[name]).map((result) => ({
      ...pick(result, ["id", "tags", ...facts]),
      ...(nodes
        ? { nodes: list(result.nodes).map((node) => cut(pick(node, ["html", "target"]))) }
        : {}),
    }));
  return {
    ...pick(report, ["url", "timestamp", "testEngine"]),
    violations: results("violations", true, ["impact", "help"]),
    incomplete: results("incomplete", true, ["impact", "help"]),
    passes: results("passes", true, []),
    inapplicable: results("inapplicable", false, []),
  };
}

function slimLighthouse(report: Json): Json {
  const categories = isObject(report.categories) ? report.categories : {};
  const accessibility = categories.accessibility;
  const audits = isObject(report.audits) ? report.audits : {};
  const wanted = isObject(accessibility)
    ? list(accessibility.auditRefs).map((one) => String(one.id))
    : [];
  return {
    ...pick(report, [
      "lighthouseVersion",
      "fetchTime",
      "finalDisplayedUrl",
      "finalUrl",
      "requestedUrl",
    ]),
    categories: isObject(accessibility)
      ? { accessibility: pick(accessibility, ["auditRefs"]) }
      : {},
    audits: Object.fromEntries(
      wanted.filter((id) => isObject(audits[id])).map((id) => [id, audits[id]]),
    ),
  };
}

function pick(from: Json, names: string[]): Json {
  return Object.fromEntries(names.filter((name) => name in from).map((name) => [name, from[name]]));
}

function cut(node: Json): Json {
  return typeof node.html === "string" ? { ...node, html: node.html.slice(0, 300) } : node;
}

/** One report, or a list of them; what is not known is sent as it is, and the api says why not. */
export function slim(document: unknown): unknown {
  if (Array.isArray(document)) {
    return document.some((one) => isObject(one) && ("violations" in one || "audits" in one))
      ? document.map(slim)
      : document;
  }
  if (isObject(document)) {
    if (Array.isArray(document.violations)) {
      return slimAxe(document);
    }
    if ("lighthouseVersion" in document) {
      return slimLighthouse(document);
    }
  }
  return document;
}

/** Several files make one report. A list inside of another is opened, except the one of pa11y. */
export function gather(documents: unknown[]): unknown {
  const slimmed = documents.map(slim);
  if (slimmed.length === 1) {
    return slimmed[0];
  }
  return slimmed.flatMap((one) =>
    Array.isArray(one) && one.some((item) => isObject(item) && "violations" in item) ? one : [one],
  );
}
