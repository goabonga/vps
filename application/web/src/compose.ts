// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// The Compose file stays here. It is read in the page, and only what `toSend` gives leaves
// it: the names and the tags of the images of the catalogue.

import { parseDocument } from "yaml";

import type { Known, Service } from "./types";

/** A service that the catalogue knows. The names stay in the page. */
export interface Found {
  /** The name of the service and of its container in the file, for the commands to copy. */
  service: string | null;
  container: string | null;
  known: Known;
  image: string;
  /** As it is written in the file. */
  written: string;
  tag: string;
  /** The version that the tag says, when it does. */
  read: string | null;
  /** It is only the default value of a variable: .env may say something else. */
  assumed: boolean;
  /** What somebody typed instead. */
  version: string;
  target: string;
}

/** A service that is left out, with the reason. Its image is only shown in the page. */
export interface Ignored {
  service: string;
  image: string | null;
}

export interface Reading {
  found: Found[];
  ignored: Ignored[];
}

export type Problem = "too-large" | "not-yaml" | "no-services" | "too-many";

export class ComposeError extends Error {
  constructor(
    readonly problem: Problem,
    /** Where the file is wrong, when it is known. */
    readonly line?: number,
  ) {
    super(problem);
  }
}

const LARGEST = 1_000_000;
/** What the api accepts. */
export const MOST = 30;

/** The tag that stands for a variable whose value is not in the file. */
export const VARIABLE = "variable";

/** The whole name of an image, as Docker reads it, and its tag without a digest. */
export function splitImage(written: string): { image: string; tag: string } {
  const [reference] = written.trim().split("@");
  const slash = reference.lastIndexOf("/");
  const colon = reference.indexOf(":", slash + 1);
  const name = colon < 0 ? reference : reference.slice(0, colon);
  const tag = colon < 0 ? "latest" : reference.slice(colon + 1);
  return { image: fullName(name), tag };
}

function fullName(name: string): string {
  const slash = name.indexOf("/");
  if (slash < 0) {
    return `docker.io/library/${name}`;
  }
  const first = name.slice(0, slash);
  if (/[.:]/.test(first) || first === "localhost") {
    const hub = first === "index.docker.io" || first === "registry-1.docker.io";
    return hub ? fullName(name.slice(slash + 1)) : name;
  }
  return `docker.io/${name}`;
}

/** The value of ${NAME:-value} when the file gives one. The one of .env is not known. */
function withDefaults(written: string): string {
  return written.replace(/\$\{\w+:?-([^{}$]*)\}/g, "$1");
}

const PLAIN = /^v?(?<version>\d+(?:\.\d+){0,3})(?:[-+].*)?$/;

/** The version of a tag, when it names a line of releases at least. */
export function versionOf(tag: string, known: Known, image: string): string | null {
  const pattern = known.images.find(({ name }) => name === image)?.pattern;
  // The catalogue writes the groups as Python does.
  const expression = pattern ? new RegExp(`^(?:${pattern.replaceAll("(?P<", "(?<")})$`) : PLAIN;
  const version = expression.exec(tag)?.groups?.version;
  return version && version.split(".").length >= known.line_size ? version : null;
}

function find(image: string, catalogue: Known[]): Known | undefined {
  return catalogue.find((known) => known.images.some(({ name }) => name === image));
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parse(text: string): unknown {
  if (text.length > LARGEST) {
    throw new ComposeError("too-large");
  }
  const document = parseDocument(text, { merge: true, logLevel: "silent" });
  if (document.errors.length > 0) {
    throw new ComposeError("not-yaml", document.errors[0].linePos?.[0].line);
  }
  try {
    // Without a limit, a few aliases of aliases fill the memory.
    return document.toJS({ maxAliasCount: 100 });
  } catch {
    throw new ComposeError("not-yaml");
  }
}

/** Reads the images of a Compose file. */
export function readCompose(text: string, catalogue: Known[]): Reading {
  const content = parse(text);
  const services = isObject(content) ? content.services : undefined;
  if (!isObject(services) || Object.keys(services).length === 0) {
    throw new ComposeError("no-services");
  }
  const reading: Reading = { found: [], ignored: [] };
  for (const [service, definition] of Object.entries(services)) {
    const written = isObject(definition) ? definition.image : undefined;
    if (typeof written !== "string") {
      reading.ignored.push({ service, image: null });
      continue;
    }
    const { image, tag } = splitImage(withDefaults(written));
    const known = find(image, catalogue);
    if (!known) {
      reading.ignored.push({ service, image: written });
      continue;
    }
    const container = isObject(definition) ? definition.container_name : undefined;
    reading.found.push({
      service,
      container: typeof container === "string" ? container : null,
      known,
      image,
      written,
      // What the api accepts as a tag. A variable that is left is not one.
      tag: /^\w[\w.-]{0,127}$/.test(tag) ? tag : VARIABLE,
      read: versionOf(tag, known, image),
      assumed: written.includes("$"),
      version: "",
      target: "",
    });
  }
  if (reading.found.length > MOST) {
    throw new ComposeError("too-many");
  }
  return reading;
}

/** The services of a saved stack, that has no names. */
export function fromServices(services: Service[], catalogue: Known[]): Found[] {
  return services.flatMap(({ image, tag, version, target }) => {
    const known = find(image, catalogue);
    return known
      ? [
          {
            service: null,
            container: null,
            known,
            image,
            written: `${image}:${tag}`,
            tag,
            read: versionOf(tag, known, image),
            assumed: false,
            version: version ?? "",
            target: target ?? "",
          },
        ]
      : [];
  });
}

/** Everything that leaves the page. */
export function toSend(found: Found[]): Service[] {
  return found.map(({ image, tag, version, target }) => ({
    image,
    tag,
    ...(version && { version }),
    ...(target && { target }),
  }));
}

/** Whether a version that somebody typed can be sent. */
export function isVersion(text: string, known: Known): boolean {
  return /^\d{1,8}(\.\d{1,8}){0,3}$/.test(text) && text.split(".").length >= known.line_size;
}
