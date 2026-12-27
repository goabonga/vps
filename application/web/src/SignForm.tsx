// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { Problem } from "./ui";
import { useAction } from "./useAction";

/** The borrower agrees with the count, or says what is wrong in it. */
export function SignForm({
  sign,
}: {
  sign: (body: { signer: string; remark: string }) => Promise<void>;
}) {
  const [signer, setSigner] = useState("");
  const [remark, setRemark] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form
      className="sign"
      onSubmit={(event) => {
        event.preventDefault();
        void run(() => sign({ signer, remark }));
      }}
    >
      <label>
        Your first and last name
        <input
          required
          maxLength={60}
          autoComplete="name"
          value={signer}
          onChange={(event) => setSigner(event.target.value)}
        />
      </label>
      <label>
        Do you disagree on something? <small>(optional)</small>
        <input
          maxLength={300}
          value={remark}
          placeholder="A chair is missing, a leg is bent…"
          onChange={(event) => setRemark(event.target.value)}
        />
      </label>
      {error && <Problem>{error}</Problem>}
      <button className="main" disabled={busy}>
        I sign this count
      </button>
    </form>
  );
}
