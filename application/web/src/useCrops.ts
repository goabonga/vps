// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import type { Client, Crop, Farm } from "./client";

/** The assumptions for the climate of the farm. An empty list until the api answers. */
export function useCrops(client: Client, farm: Farm): Crop[] {
  const [crops, setCrops] = useState<Crop[]>([]);
  const { last_frost, first_frost } = farm;
  useEffect(() => {
    let left = false;
    client
      .crops({ last_frost, first_frost } as Farm)
      .then((answer) => {
        if (!left) {
          setCrops(answer);
        }
      })
      // The plan carries the values that it uses: the page works without this list.
      .catch(() => undefined);
    return () => {
      left = true;
    };
  }, [client, last_frost, first_frost]);
  return crops;
}
