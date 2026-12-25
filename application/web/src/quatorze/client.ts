// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type {
  CatalogueEntry,
  IngredientChange,
  MenuChange,
  MenuDish,
  PublicSheet,
  RecipeChange,
  Sheet,
  Whole,
} from "./types";

/** What the api refused, with its code. The code is "network" when it did not answer. */
export class ApiError extends Error {
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(code: string, details: Record<string, unknown> = {}) {
    super(code);
    this.code = code;
    this.details = details;
  }

  /** A detail that is a list of names. */
  names(key: string): string[] {
    const value = this.details[key];
    return Array.isArray(value) ? value.map(String) : [];
  }
}

async function send<T>(
  url: string,
  method: string,
  body?: unknown,
  secret?: string,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (secret) headers["Authorization"] = `Bearer ${secret}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      referrerPolicy: "no-referrer",
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError("network");
  }
  const answer: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (answer as { detail?: unknown } | null)?.detail;
    const coded = detail && typeof detail === "object" && !Array.isArray(detail);
    const details = coded ? (detail as Record<string, unknown>) : {};
    const code = response.status === 422 ? "invalid" : "unavailable";
    throw new ApiError(typeof details.code === "string" ? details.code : code, details);
  }
  return answer as T;
}

/** The calls that need no secret. */
export function openApi(apiUrl: string) {
  const root = `${apiUrl}/api/quatorze`;
  return {
    create: (name: string, menu: string) =>
      send<{ secret: string }>(`${root}/kitchens`, "POST", { name, menu }),
    example: () => send<{ secret: string }>(`${root}/examples`, "POST"),
    sheet: (code: string, signal: AbortSignal) =>
      send<PublicSheet>(
        `${root}/public/${encodeURIComponent(code)}`,
        "GET",
        undefined,
        undefined,
        signal,
      ),
  };
}

/** The calls of a kitchen. Its secret only travels in a header. */
export function openKitchen(apiUrl: string, secret: string) {
  const root = `${apiUrl}/api/quatorze`;
  const call = <T = Whole>(method: string, path: string, body?: unknown) =>
    send<T>(`${root}${path}`, method, body, secret);
  return {
    read: (signal?: AbortSignal) =>
      send<Whole>(`${root}/kitchen`, "GET", undefined, secret, signal),
    catalogue: () => send<CatalogueEntry[]>(`${root}/catalogue`, "GET"),
    rename: (name: string) => call("PUT", "/kitchen", { name }),
    changeSecret: () => call<{ secret: string }>("POST", "/kitchen/secret"),
    remove: () => call<null>("DELETE", "/kitchen"),
    addIngredient: (name: string) => call("POST", "/ingredients", { name }),
    changeIngredient: (id: string, change: IngredientChange) =>
      call("PUT", `/ingredients/${id}`, change),
    removeIngredient: (id: string) => call("DELETE", `/ingredients/${id}`),
    addRecipe: (recipe: RecipeChange, menu?: string, section = "") =>
      call("POST", "/recipes", menu ? { ...recipe, menu, section } : recipe),
    changeRecipe: (id: string, recipe: RecipeChange) => call("PUT", `/recipes/${id}`, recipe),
    approveRecipe: (id: string, contains: string[], traces: string[]) =>
      call("POST", `/recipes/${id}/approve`, { contains, traces }),
    removeRecipe: (id: string) => call("DELETE", `/recipes/${id}`),
    addMenu: (menu: MenuChange) => call("POST", "/menus", menu),
    changeMenu: (id: string, menu: MenuChange, dishes: MenuDish[]) =>
      call("PUT", `/menus/${id}`, { ...menu, dishes }),
    copyMenu: (id: string, menu: MenuChange) => call("POST", `/menus/${id}/copy`, menu),
    removeMenu: (id: string) => call("DELETE", `/menus/${id}`),
    publish: (id: string, digest: string) => call("POST", `/menus/${id}/publish`, { digest }),
    sheet: (menu: string, number: number) => call<Sheet>("GET", `/menus/${menu}/sheets/${number}`),
  };
}

export type KitchenApi = ReturnType<typeof openKitchen>;
