// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useMemo } from "react";
import qrcode from "qrcode-generator";

/** The light border that a reader needs, in modules. */
const MARGIN = 4;

export function Qr({ text, title }: { text: string; title: string }) {
  const { path, size } = useMemo(() => {
    // Level M: a label on a crate gets scratched.
    const code = qrcode(0, "M");
    code.addData(text);
    code.make();
    const count = code.getModuleCount();
    let path = "";
    for (let row = 0; row < count; row += 1) {
      for (let column = 0; column < count; column += 1) {
        if (code.isDark(row, column)) {
          path += `M${column + MARGIN} ${row + MARGIN}h1v1h-1z`;
        }
      }
    }
    return { path, size: count + 2 * MARGIN };
  }, [text]);
  return (
    <svg className="qr" role="img" aria-label={title} viewBox={`0 0 ${size} ${size}`}>
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" shapeRendering="crispEdges" />
    </svg>
  );
}
