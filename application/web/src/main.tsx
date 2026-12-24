// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "@fontsource/atkinson-hyperlegible/latin-400.css";
import "@fontsource/atkinson-hyperlegible/latin-700.css";

import "./index.css";

import { App } from "./App";
import { readConfig } from "./config";

const root = document.getElementById("root");
if (!root) {
  throw new Error("index.html has no #root element");
}

createRoot(root).render(
  <StrictMode>
    <App config={readConfig()} />
  </StrictMode>,
);
