// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Version } from "./api";

/** The commands that check a package, with nothing but OpenSSH. */
export function verification(version: Version, signers: string[]): string {
  const allowed = signers.map((line) => {
    const [type, key] = line.split(" ");
    return `chevetre namespaces="chevetre" ${type} ${key}`;
  });
  const { file_name: file, signature } = version;
  return [
    `cat > signers <<'END'\n${allowed.join("\n")}\nEND`,
    `cat > ${file}.sig <<'END'\n${signature.trim()}\nEND`,
    `ssh-keygen -Y verify -f signers -I chevetre -n chevetre -s ${file}.sig < ${file}`,
  ].join("\n");
}
