// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What the page shows of the api. */
export interface ApiState {
  healthy: boolean;
  version: string;
}

export type Period = "month" | "year";

export interface Plan {
  name: string;
  title: string;
  /** In cents. */
  month: number;
  year: number;
  credits: number;
  per_minute: number;
}

export type Task =
  | "chat"
  | "embeddings"
  | "rerank"
  | "transcription"
  | "speech"
  | "generation"
  | "edit"
  | "pipeline"
  | "images";

export interface Model {
  id: string;
  inference: {
    title: string;
    task: Task;
    /** The address that it answers, after /api. */
    route: string;
    abilities: ("stream" | "tools" | "vision" | "json")[];
    /** In tokens, with the answer. */
    context: number | null;
    license: string;
    /** The words that its licence asks to show. */
    attribution: string | null;
    origin: string;
    repository: string | null;
    revision: string | null;
    megabytes: number;
    credits: number;
    per: string;
    /** For the customer whose request wakes the machine. */
    start_credits: number;
    hardware: string;
    machine: "asleep" | "starting" | "ready" | "stopping" | "on request" | "unavailable";
    waits_for: "license" | "terms" | "data" | null;
    start_seconds: number | null;
    /** How it was really run. null: nobody tried it. */
    tried: string | null;
    voices: string[] | null;
    pipeline: string | null;
  };
}

export interface Offer {
  /** How the product is called. */
  name: string;
  plans: Plan[];
  currency: string;
  /** What to say beside the prices, such as "an example". */
  note: string;
  terms_version: string;
  grace_days: number;
  open: { accounts: boolean; payment: boolean };
  keep_minutes: number;
  wait_seconds: number;
  models: Model[];
}

export interface Subscription {
  state: "none" | "active" | "ending" | "unpaid" | "blocked" | "withdrawn" | "ended";
  opens: boolean;
  until: string | null;
  plan: string | null;
  period: Period | null;
  started_at: string | null;
  order: string | null;
  may_withdraw: boolean;
  must_ask_delivery: boolean;
}

export interface Account {
  email: string;
  subscription: Subscription;
}

export interface Key {
  id: string;
  name: string;
  hint: string;
  monthly_limit: number | null;
  used: number;
  created_at: string;
  revoked: boolean;
  used_on: string | null;
}

export interface Consumption {
  month: {
    plan: string;
    limit: number;
    used: number;
    ends_at: string;
    per_minute: number;
  } | null;
  closed: { code: string; message: string } | null;
  keys: Key[];
  days: { day: string; model: string; requests: number; failed: number; credits: number }[];
}

export interface Asked {
  at: string;
  key: string | null;
  model: string;
  state: "reserved" | "done" | "cut" | "failed";
  error: string | null;
  credits: number;
  waited_ms: number;
  took_ms: number;
}

/** An error of the api: `code` says which one, for the page to explain it. */
export class ApiError extends Error {
  readonly code: string;
  /** When to send the request again, in seconds. */
  readonly after: number;

  constructor(code: string, message = "", after = 0) {
    super(message || code);
    this.code = code;
    this.after = after;
  }
}

const MESSAGES: Record<string, string> = {
  away: "The service does not answer. Check your connection, then try again.",
  busy: "Too many people are signing in. Try again in an hour.",
  changed: "The price or the terms have just changed. Reload the page to read them again.",
  closed: "This service is not open yet.",
  email: "This is not the address of this account.",
  invalid: "The service did not understand the request. Check what you wrote.",
  link: "This link was already used, or has expired. Ask for a new one.",
  "no-subscription": "There is no running subscription on this account.",
  "no-withdrawal": "It is too late to withdraw: the time has passed, or you started the service.",
  "signed-out": "Sign in first.",
  stripe: "The payment service does not answer. Try again in a few minutes.",
  subscribed: "You already have a subscription.",
  "too-many": "Too many requests. Try again in a few minutes.",
};

export function explain(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return MESSAGES.away;
  }
  // The api of the models explains its errors itself.
  const said = error.message === error.code ? "" : sentence(error.message);
  return MESSAGES[error.code] ?? (said || "Something went wrong in the service. Try again later.");
}

function sentence(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1) + (text.endsWith(".") ? "" : ".");
}

export function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : "away";
}

interface Answer {
  detail?: { code?: string };
  error?: { code?: string; message?: string };
}

async function failure(response: Response): Promise<ApiError> {
  const answer = (await response.json().catch(() => ({}))) as Answer;
  const invalid = response.status === 422 ? "invalid" : "error";
  const code = answer.detail?.code ?? answer.error?.code ?? invalid;
  const after = Number(response.headers.get("Retry-After")) || 0;
  return new ApiError(code, answer.error?.message, after);
}

export class Api {
  readonly url: string;

  constructor(url: string) {
    this.url = url;
  }

  private async send(
    method: string,
    path: string,
    body?: BodyInit,
    type = "application/json",
    signal?: AbortSignal,
  ): Promise<Response> {
    // The api only accepts a change that carries this header: a form of another site cannot.
    const headers: Record<string, string> = { "X-Chevetre": "1" };
    if (body !== undefined && type) {
      headers["Content-Type"] = type;
    }
    const response = await fetch(`${this.url}/api${path}`, {
      method,
      // GET is a simple request: without the header, the browser asks nothing first.
      headers: method === "GET" ? {} : headers,
      credentials: "include",
      body,
      signal,
    });
    if (!response.ok) {
      throw await failure(response);
    }
    return response;
  }

  async call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    const text = body === undefined ? undefined : JSON.stringify(body);
    return (await (await this.send(method, path, text, undefined, signal)).json()) as T;
  }

  get<T>(path: string, signal?: AbortSignal): Promise<T> {
    return this.call<T>("GET", path, undefined, signal);
  }

  post<T>(path: string, body?: unknown): Promise<T> {
    return this.call<T>("POST", path, body);
  }

  delete<T>(path: string, body?: unknown): Promise<T> {
    return this.call<T>("DELETE", path, body);
  }

  /** Calls a model as a program would, with the session of the page in place of a key. */
  async tryModel(route: string, body: object | FormData | Blob): Promise<Response> {
    const path = `/inference/try${route.replace("/v1", "")}`;
    if (body instanceof FormData) {
      // The browser writes the type, with the limit between the fields.
      return this.send("POST", path, body, "");
    }
    return body instanceof Blob
      ? this.send("POST", path, body, "application/octet-stream")
      : this.send("POST", path, JSON.stringify(body));
  }
}

async function get(url: string, signal: AbortSignal): Promise<Record<string, string>> {
  const response = await fetch(url, { signal });
  if (!response.ok) {
    throw new Error(`GET ${url} answered ${response.status}`);
  }
  return (await response.json()) as Record<string, string>;
}

/** Asks the api for its health and its version; fails when it does not answer. */
export async function fetchApiState(apiUrl: string, signal: AbortSignal): Promise<ApiState> {
  const [health, version] = await Promise.all([
    get(`${apiUrl}/api/health`, signal),
    get(`${apiUrl}/api/version`, signal),
  ]);
  return { healthy: health.status === "ok", version: version.version ?? "" };
}
