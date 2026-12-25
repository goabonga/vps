// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import "react";

declare module "react" {
  interface CSSProperties {
    /** The values that the style sheet reads. */
    [name: `--${string}`]: string | number | undefined;
  }
}
