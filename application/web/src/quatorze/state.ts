// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { createContext, useContext } from "react";

import type { KitchenApi } from "./client";
import type { Whole } from "./types";

/** The open kitchen, for its views. */
export interface KitchenState {
  secret: string;
  api: KitchenApi;
  whole: Whole;
  /** Does a change and shows what it gives. Answers false when it was refused: the reason is
   * then on the screen. */
  act: (change: (api: KitchenApi) => Promise<Whole>) => Promise<boolean>;
  busy: boolean;
}

export const KitchenContext = createContext<KitchenState | null>(null);

export function useKitchen(): KitchenState {
  const state = useContext(KitchenContext);
  if (!state) throw new Error("no kitchen is open");
  return state;
}
