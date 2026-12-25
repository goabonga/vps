// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { useAction } from "../action";
import type { Account, Api } from "../api";
import { Notice } from "../ui";

/** Asks the seller for a model that is missing. */
export function Wish({
  api,
  account,
  wanted = "",
}: {
  api: Api;
  account: Account | null | undefined;
  wanted?: string;
}) {
  const [model, setModel] = useState(wanted);
  const [sent, setSent] = useState(false);
  const { busy, failure, run } = useAction();

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.post("/inference/wishes", { model });
      setSent(true);
    });
  }

  return (
    <>
      <h2 id="try">Ask for a model</h2>
      {sent ? (
        <Notice>The seller will read it. No date is promised.</Notice>
      ) : account ? (
        <form onSubmit={submit}>
          <label>
            Its name on Hugging Face
            <input
              required
              pattern="[a-zA-Z0-9][\w.\-]*/[\w.\-]+"
              placeholder="owner/name"
              value={model}
              onChange={(event) => setModel(event.target.value)}
            />
          </label>
          <button disabled={busy}>Ask for it</button>
          {failure}
        </form>
      ) : (
        <p>
          <a href="#/account">Sign in</a> to ask for one. A model needs a licence that allows a
          sale, weights that run no code, and a machine that holds it.
        </p>
      )}
    </>
  );
}
