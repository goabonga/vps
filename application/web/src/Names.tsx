// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import type { Reading, Substance } from "./client";
import { resultOf } from "./words";

/** The name of a substance: the official one, in French, when we have none in English. */
export function Name({ substance }: { substance: Substance }) {
  return substance.english || <span lang="fr">{substance.name}</span>;
}

/** The official name, where the English one is not enough to find it in the bulletin. */
export function Official({ substance }: { substance: Substance }) {
  return (
    substance.english !== "" &&
    substance.english !== substance.name && (
      <small>
        official name: <span lang="fr">{substance.name}</span>
      </small>
    )
  );
}

/** A result, with the words of the laboratory when it has no number. */
export function Result({
  reading,
  unit,
}: {
  reading: Pick<Reading, "text" | "kind">;
  unit: string;
}) {
  return (
    <>
      {resultOf(reading, unit)}
      {reading.kind === "text" && (
        <>
          {" "}
          (<span lang="fr">{reading.text}</span>)
        </>
      )}
    </>
  );
}
