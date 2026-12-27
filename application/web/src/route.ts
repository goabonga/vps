// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

/** Which sheet the address asks for: "#/35238/035004230". The town "example" is invented. */
export interface Route {
  town: string;
  network: string;
}

const PATTERN = /^#\/([0-9][0-9AB][0-9]{3}|example)(?:\/([0-9A-Z]{9}))?$/;

export function readRoute(hash: string): Route {
  const found = PATTERN.exec(hash);
  return { town: found?.[1] ?? "", network: found?.[2] ?? "" };
}

export function linkTo(town: string, network = ""): string {
  return network ? `#/${town}/${network}` : `#/${town}`;
}
