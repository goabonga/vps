// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// Answers of the real api, cut to a few applications and three steps.

import type { Known, Plan } from "../src/types";
import answers from "./answers.json";

export const catalogue = answers.catalogue as Known[];
export const plan = answers.plan as Plan;
