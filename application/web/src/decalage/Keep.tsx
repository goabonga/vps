// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useRef, useState } from "react";

import { ApiError } from "./client";
import { day } from "./words";

/** Keeps a summary on the server, and gives its link. */
export function Keep({
  onKeep,
}: {
  onKeep: () => Promise<{ secret: string; expires_on: string }>;
}) {
  const [state, setState] = useState<"idle" | "busy" | { link: string; until: string } | string>(
    "idle",
  );
  const field = useRef<HTMLInputElement>(null);
  const keep = async () => {
    setState("busy");
    try {
      const { secret, expires_on } = await onKeep();
      const page = window.location.href.split("#")[0];
      setState({ link: `${page}#${secret}`, until: expires_on });
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      setState(
        status === 429
          ? "Many summaries have just been kept: try again in an hour."
          : "The summary could not be kept. Try again, or print the page.",
      );
    }
  };
  if (typeof state === "object") {
    return (
      <div className="kept" role="status">
        <label>
          Your link, the only key to this summary
          <input
            ref={field}
            readOnly
            autoFocus
            value={state.link}
            onFocus={(event) => event.target.select()}
          />
        </label>
        <p>
          <button
            type="button"
            className="button"
            onClick={() => {
              field.current?.select();
              void navigator.clipboard?.writeText(state.link);
            }}
          >
            Copy the link
          </button>{" "}
          <a href={state.link} target="_blank" rel="noreferrer">
            Open the summary
          </a>
        </p>
        <p className="note">
          Nobody can find it again if you lose it. Whoever has it can read the summary and delete
          it. It is erased on {day(state.until)}.
        </p>
      </div>
    );
  }
  return (
    <>
      <button type="button" className="button" disabled={state === "busy"} onClick={keep}>
        {state === "busy" ? "Sending…" : "Keep this summary for a year"}
      </button>{" "}
      <button type="button" className="quiet" onClick={() => window.print()}>
        Print
      </button>
      {state !== "idle" && state !== "busy" && (
        <p className="note warn" role="alert">
          {state}
        </p>
      )}
    </>
  );
}
