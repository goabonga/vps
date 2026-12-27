// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Answer } from "./client";
import { STAGES } from "./words";

const NUMBER = new Intl.NumberFormat("en-GB");

/** How many notices each question left, and how many it took away. */
export function Sieve({ stages }: { stages: Answer["stages"] }) {
  return (
    <ol className="sieve" aria-label="The sorting, question by question">
      {stages.map(({ code, count }, index) => {
        const fell = index ? stages[index - 1].count - count : 0;
        return (
          <li key={code} className={`stage stage-${code}`}>
            <strong>{NUMBER.format(count)}</strong>
            <span className="kept">{STAGES[code]?.label}</span>
            {index > 0 && (
              <span className="fell">
                {fell > 0 ? `− ${NUMBER.format(fell)} ${STAGES[code]?.fell}` : "none taken away"}
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
