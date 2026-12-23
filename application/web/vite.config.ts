// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

import pkg from "./package.json" with { type: "json" };

export default defineConfig({
  plugins: [react()],
  // The manifest tells the ssr which files the page loads.
  build: { manifest: true },
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  // In development, the api of `make run-api` is on the origin of the page.
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
