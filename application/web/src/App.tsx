// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { AppConfig } from "./config";
import { Console } from "./console/Console";

export function App({ config }: { config: AppConfig }) {
  return <Console config={config} />;
}
