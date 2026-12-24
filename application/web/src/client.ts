// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the api of rebours reads and answers. The secret of the link is only in a header. */

export type CropId = string;
export type Source = "eurostat" | "handbook" | "bulletin" | "guess" | "grower";
export type BasketState = "full" | "short" | "thin";

export interface Farm {
  name: string;
  first: string;
  last: string;
  baskets: number;
  variety: number;
  beds: number;
  tunnel_beds: number;
  bed_metres: number;
  bed_centimetres: number;
  margin: number;
  last_frost: string;
  first_frost: string;
  tunnel_weeks: number;
}

export interface Custom {
  yield_grams?: number | null;
  days?: number | null;
  nursery?: number | null;
  hold?: number | null;
  store?: number | null;
  start?: string | null;
  end?: string | null;
}

export interface Line {
  id: string;
  crop: CropId;
  portion: number;
  first: string;
  last: string;
  every: number;
  tunnel: boolean;
  custom: Custom;
}

interface Named {
  id: string;
  line: string;
  rank: number;
  planned: string;
}

export type Change =
  | (Named & { kind: "late"; weeks: number })
  | (Named & { kind: "lost"; week: string; percent: number })
  | (Named & { kind: "place"; bed: number })
  | { kind: "resow"; id: string; line: string; planned: string; quarters: number };

export interface Plan {
  farm: Farm;
  lines: Line[];
  changes: Change[];
  now: string | null;
}

export interface Cause {
  kind: "early" | "season" | "late" | "lost" | "bed" | "too_late" | "room";
  nearest?: string;
  planting?: string;
  by?: string;
}

export interface Item {
  line: string;
  need: number;
  planned: number;
  expected: number;
  causes: Cause[];
}

/** Whether a vegetable is in the basket: with nearly the promised weight, as the api counts. */
export function isHeld(item: Pick<Item, "need" | "expected">): boolean {
  return item.expected >= 0.9 * item.need;
}

export interface Basket {
  week: string;
  items: Item[];
  planned: { count: number; state: BasketState };
  expected: { count: number; state: BasketState };
}

export interface Method {
  yield_grams: number;
  days: number;
  nursery: number;
  hold: number;
  store: number;
  continuous: boolean;
  start: string;
  end: string;
  sources: Record<string, Source>;
}

export interface Planting {
  key: string;
  line: string;
  rank: number | string;
  sow: string;
  plant: string;
  ready: string;
  free: string;
  until: string;
  latest: string;
  quarters: number;
  first: string | null;
  last: string | null;
  late: number;
  lost: number;
}

export interface Piece {
  planting: string;
  bed: string;
  quarters: number[];
  wanted: string;
  start: string;
  ready: string;
  free: string | null;
  until: string;
  state: "ok" | "lost" | "too_late" | "no_room";
  by: string | null;
}

export interface Sowing {
  sow: string;
  plant: string;
  ready: string;
  weeks: string[];
  quarters: number;
  empty: number;
}

export interface Result {
  now: string;
  baskets: Basket[];
  lines: { id: string; method: Method }[];
  plantings: Planting[];
  planned: Piece[];
  actual: Piece[];
  load: { week: string; open: number; tunnel: number }[];
  orphans: string[];
  advice: {
    again: { line: string; missing: string[]; sowing: Sowing | null }[];
    others: (Sowing & { crop: CropId; portion: number })[];
  };
}

export interface View {
  revision: number;
  deleted_on: string;
  plan: Plan;
  result: Result;
}

export interface Crop {
  id: CropId;
  yield_grams: number;
  days: number;
  days_range: [number, number];
  nursery: number;
  hold: number;
  store: number;
  continuous: boolean;
  portion: number;
  window: [string, string];
  yield_source: Source;
}

/** An answer that is not a success; code is the one of the api, or "network". */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status = 0,
  ) {
    super(code);
  }
}

async function codeOf(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: { code?: string } };
    return body.detail?.code ?? (response.status === 422 ? "invalid" : "unknown");
  } catch {
    return "unknown";
  }
}

export class Client {
  constructor(
    private readonly apiUrl: string,
    private readonly key = "",
  ) {}

  private async call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {};
    if (this.key) {
      headers.Authorization = `Bearer ${this.key}`;
    }
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    let response: Response;
    try {
      response = await fetch(`${this.apiUrl}/api/rebours${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError("network");
    }
    if (!response.ok) {
      throw new ApiError(await codeOf(response), response.status);
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  crops = (farm?: Farm) => {
    const frosts = farm ? `?last_frost=${farm.last_frost}&first_frost=${farm.first_frost}` : "";
    return this.call<Crop[]>("GET", `/crops${frosts}`);
  };
  create = (farm: Partial<Farm>) => this.call<View & { secret: string }>("POST", "/plans", farm);
  example = () => this.call<View & { secret: string }>("POST", "/plans/example");
  read = () => this.call<View>("GET", "/plan");
  write = (revision: number, plan: Plan) => this.call<View>("PUT", "/plan", { revision, plan });
  remove = () => this.call<void>("DELETE", "/plan");
}
