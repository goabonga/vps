// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { useAction } from "../action";
import type { Api } from "../api";
import { Notice } from "../ui";

/** Anybody may tell the seller of an abuse, without an account. */
export function Report({ api }: { api: Api }) {
  const [text, setText] = useState("");
  const [contact, setContact] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, failure, run } = useAction();

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.post("/inference/reports", { text, contact });
      setSent(true);
    });
  }

  return (
    <section className="narrow">
      <h1>Report an abuse</h1>
      <p>
        A picture, a voice or a text that this service made and that harms somebody, or a use that{" "}
        <a href="#/uses">the rules</a> forbid.
      </p>
      {sent ? (
        <Notice>Your report is sent. Thank you.</Notice>
      ) : (
        <form onSubmit={submit}>
          <label>
            What happened, and where it can be seen
            <textarea
              required
              minLength={10}
              maxLength={1000}
              rows={6}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          <label>
            Where to answer you, if you want
            <input
              maxLength={254}
              value={contact}
              onChange={(event) => setContact(event.target.value)}
            />
          </label>
          <button disabled={busy}>Send the report</button>
          {failure}
        </form>
      )}
    </section>
  );
}
