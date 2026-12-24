// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { describe, expect, it } from "vitest";

import {
  ComposeError,
  fromServices,
  isVersion,
  readCompose,
  splitImage,
  toSend,
  VARIABLE,
  versionOf,
} from "../src/compose";
import { catalogue } from "./answers";

const nextcloud = catalogue.find(({ id }) => id === "nextcloud")!;
const postgresql = catalogue.find(({ id }) => id === "postgresql")!;

const compose = (image: string) => `services:\n  one:\n    image: ${image}\n`;
const first = (image: string) => readCompose(compose(image), catalogue).found[0];

function problemOf(text: string): ComposeError {
  try {
    readCompose(text, catalogue);
  } catch (error) {
    return error as ComposeError;
  }
  throw new Error("the text was read");
}

describe("splitImage", () => {
  it.each([
    ["nextcloud", "docker.io/library/nextcloud", "latest"],
    ["nextcloud:31", "docker.io/library/nextcloud", "31"],
    ["library/nextcloud:31", "docker.io/library/nextcloud", "31"],
    ["index.docker.io/library/nextcloud:31", "docker.io/library/nextcloud", "31"],
    ["index.docker.io/nextcloud:31", "docker.io/library/nextcloud", "31"],
    ["nextcloud:31@sha256:abc", "docker.io/library/nextcloud", "31"],
    ["registry.test:5000/nextcloud", "registry.test:5000/nextcloud", "latest"],
    ["localhost/nextcloud:31", "localhost/nextcloud", "31"],
    ["ghcr.io/immich-app/immich-server:v2", "ghcr.io/immich-app/immich-server", "v2"],
  ])("reads %s", (written, image, tag) => {
    expect(splitImage(written)).toEqual({ image, tag });
  });
});

describe("versionOf", () => {
  it.each([
    ["31.0.2-apache", "31.0.2"],
    ["31", "31"],
    ["latest", null],
    ["stable-fpm", null],
  ])("reads %s of Nextcloud", (tag, version) => {
    expect(versionOf(tag, nextcloud, "docker.io/library/nextcloud")).toBe(version);
  });

  it("asks for the line of the releases at least", () => {
    const immich = catalogue.find(({ id }) => id === "immich")!;
    const image = "ghcr.io/immich-app/immich-server";
    expect(versionOf("v2", { ...immich, line_size: 2 }, image)).toBeNull();
    expect(versionOf("v2.7", { ...immich, line_size: 2 }, image)).toBe("2.7");
  });
});

describe("readCompose", () => {
  it("keeps the names for the commands", () => {
    const { found } = readCompose(
      "services:\n  db:\n    image: postgres:16\n    container_name: my-db\n",
      catalogue,
    );
    expect(found).toMatchObject([
      { service: "db", container: "my-db", known: postgresql, tag: "16", read: "16" },
    ]);
  });

  it("follows the anchors and the merge keys", () => {
    const text = `x-base: &base\n  image: nextcloud:31\nservices:\n  one:\n    <<: *base\n`;
    expect(readCompose(text, catalogue).found[0].tag).toBe("31");
  });

  it("takes the default value of a variable, and says that it may be another one", () => {
    expect(first("nextcloud:${VERSION:-31.0.2}")).toMatchObject({ tag: "31.0.2", assumed: true });
    expect(first("nextcloud:31.0.2")).toMatchObject({ assumed: false });
  });

  it.each(["nextcloud:${VERSION}", "nextcloud:$VERSION", "nextcloud:${VERSION:?missing}"])(
    "does not know the version of %s",
    (image) => {
      expect(first(image)).toMatchObject({ tag: VARIABLE, read: null });
    },
  );

  it("leaves out what is built or unknown", () => {
    const text = `services:\n  a:\n    build: .\n  b:\n    image: private.test/x:1\n  c:\n`;
    expect(readCompose(text, catalogue)).toEqual({
      found: [],
      ignored: [
        { service: "a", image: null },
        { service: "b", image: "private.test/x:1" },
        { service: "c", image: null },
      ],
    });
  });

  it("says where the file is wrong", () => {
    expect(problemOf("services:\n  a: [\n")).toMatchObject({ problem: "not-yaml" });
    expect(problemOf("services:\n  a: 1\n  a: 2\n").line).toBe(3);
  });

  it.each(["", "hello", "- a", "services:", "services: []", "version: 3"])(
    "says that there is no service in %j",
    (text) => {
      expect(problemOf(text).problem).toBe("no-services");
    },
  );

  it("refuses a file that is too large, or grows when it is read", () => {
    expect(problemOf("#".repeat(1_000_001)).problem).toBe("too-large");
    const bomb = [`a: &a [${"x,".repeat(20)}]`];
    for (let index = 1; index < 9; index++) {
      const last = String.fromCharCode(96 + index);
      const next = String.fromCharCode(97 + index);
      bomb.push(`${next}: &${next} [${`*${last},`.repeat(20)}]`);
    }
    expect(problemOf(bomb.join("\n")).problem).toBe("not-yaml");
  });

  it("refuses more services than the api accepts", () => {
    const many = Array.from({ length: 31 }, (_, n) => `  s${n}:\n    image: nextcloud:31\n`);
    expect(problemOf(`services:\n${many.join("")}`).problem).toBe("too-many");
  });
});

describe("toSend", () => {
  it("only gives the names, the tags and what somebody typed", () => {
    const [found] = readCompose(
      "services:\n  a:\n    image: nextcloud:latest\n    container_name: b\n",
      catalogue,
    ).found;
    expect(toSend([found])).toEqual([{ image: "docker.io/library/nextcloud", tag: "latest" }]);
    const asked = { ...found, version: "31.0.2", target: "33" };
    expect(toSend([asked])).toEqual([
      { image: "docker.io/library/nextcloud", tag: "latest", version: "31.0.2", target: "33" },
    ]);
  });

  it("gives back what a saved stack holds", () => {
    const services = [{ image: "docker.io/library/postgres", tag: "16", target: "18" }];
    expect(toSend(fromServices(services, catalogue))).toEqual(services);
    expect(fromServices([{ image: "x.test/gone", tag: "1" }], catalogue)).toEqual([]);
  });
});

describe("isVersion", () => {
  it("wants numbers, and enough of them", () => {
    expect(isVersion("31.0.2", nextcloud)).toBe(true);
    expect(isVersion("v31", nextcloud)).toBe(false);
    expect(isVersion("31", { ...nextcloud, line_size: 2 })).toBe(false);
  });
});
