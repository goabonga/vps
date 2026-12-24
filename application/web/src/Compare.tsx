// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

/** Two pictures of the same size, one over the other. The keyboard moves the limit too. */
export function Compare({
  before,
  after,
  alt,
  width,
  height,
}: {
  before: string;
  after: string;
  alt: string;
  width?: number;
  height?: number;
}) {
  const [limit, setLimit] = useState(50);
  return (
    <div className="compare">
      <div className="pictures">
        <img src={after} alt={alt} width={width} height={height} />
        <img
          src={before}
          alt=""
          className="over"
          style={{ clipPath: `inset(0 ${100 - limit}% 0 0)` }}
        />
        <span className="limit" style={{ left: `${limit}%` }} />
        <span className="side left">Before</span>
        <span className="side right">After</span>
      </div>
      <input
        type="range"
        min={0}
        max={100}
        value={limit}
        aria-label="How much of the picture before to show"
        onChange={(event) => setLimit(Number(event.target.value))}
      />
    </div>
  );
}
