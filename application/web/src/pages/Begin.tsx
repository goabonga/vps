// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Api } from "../api";
import { useAction } from "../action";
import { Notice } from "../ui";

/** The agreement that the service needs while the customer can still withdraw. */
export function Begin({ api, refresh }: { api: Api; refresh: () => Promise<void> }) {
  const [agreed, setAgreed] = useState(false);
  const { busy, run, failure } = useAction();
  const begin = () =>
    run(async () => {
      await api.post("/chevetre/delivery");
      await refresh();
    });
  return (
    <Notice>
      <h2>Start the service now?</h2>
      <p>
        You can still withdraw and be refunded. This right ends when you ask for the service to
        start before the end of the 14 days.
      </p>
      <label className="choice">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(event) => setAgreed(event.target.checked)}
        />
        <span>
          I ask for the service to start now, and I acknowledge that I lose my right of withdrawal.
        </span>
      </label>
      {failure}
      <p className="actions">
        <button type="button" disabled={!agreed || busy} onClick={begin}>
          Start now
        </button>
      </p>
    </Notice>
  );
}
