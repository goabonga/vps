// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type Client, type Plan, type View } from "./client";

export type Saving = "saved" | "waiting" | "saving" | "failed";

/** What the page needs from the plan of a link. */
export interface Workshop {
  view: View;
  /** The plan as it is being written: the api answers a moment later. */
  plan: Plan;
  saving: Saving;
  /** The code of what went wrong, or an empty text. */
  error: string;
  change: (edit: (plan: Plan) => Plan) => void;
  reload: () => void;
}

/** Long enough to type a number. */
export const PAUSE = 450;

/** Reads a plan, and saves each change by itself. The requests follow each other. */
export function usePlan(client: Client): { workshop?: Workshop; error: string } {
  const [view, setView] = useState<View>();
  const [plan, setPlan] = useState<Plan>();
  const [saving, setSaving] = useState<Saving>("saved");
  const [error, setError] = useState("");
  const [asked, setAsked] = useState(0);
  // What the timers and the answers need: the last values, not the ones of a past render.
  const latest = useRef({ plan: undefined as Plan | undefined, revision: 0, busy: false });
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    let left = false;
    client
      .read()
      .then((answer) => {
        if (!left) {
          latest.current = { plan: answer.plan, revision: answer.revision, busy: false };
          setView(answer);
          setPlan(answer.plan);
          setSaving("saved");
          setError("");
        }
      })
      .catch((problem: unknown) => {
        if (!left) {
          setError(problem instanceof ApiError ? problem.code : "unknown");
        }
      });
    return () => {
      left = true;
      clearTimeout(timer.current);
    };
  }, [client, asked]);

  const save = useCallback(async () => {
    const state = latest.current;
    if (state.busy || !state.plan) {
      return;
    }
    state.busy = true;
    try {
      let sent: Plan | undefined;
      // What was changed while the last request was on its way goes in the next one.
      while (sent !== state.plan) {
        sent = state.plan;
        setSaving("saving");
        const answer = await client.write(state.revision, sent);
        state.revision = answer.revision;
        setView(answer);
      }
      setSaving("saved");
      setError("");
    } catch (problem) {
      setSaving("failed");
      setError(problem instanceof ApiError ? problem.code : "unknown");
    } finally {
      state.busy = false;
    }
  }, [client]);

  const change = useCallback(
    (edit: (plan: Plan) => Plan) => {
      const state = latest.current;
      if (!state.plan) {
        return;
      }
      state.plan = edit(state.plan);
      setPlan(state.plan);
      setSaving("waiting");
      clearTimeout(timer.current);
      timer.current = setTimeout(() => void save(), PAUSE);
    },
    [save],
  );

  // Leaving with a change that is not saved asks first.
  useEffect(() => {
    if (saving === "saved") {
      return;
    }
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [saving]);

  const reload = useCallback(() => setAsked((times) => times + 1), []);
  if (!view || !plan) {
    return { error };
  }
  return { workshop: { view, plan, saving, error, change, reload }, error };
}
