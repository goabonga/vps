// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Api, Catalogue } from "../api";
import { afterSignIn, go, remember } from "../route";
import { useAction } from "../action";

export function SignIn({
  api,
  catalogue,
  after,
  title = "Sign in",
}: {
  api: Api;
  catalogue: Catalogue;
  after?: string;
  title?: string;
}) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(0);
  const { busy, run, failure } = useAction();

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const { minutes } = await api.post<{ minutes: number }>("/links", { email });
      if (after) {
        remember(after);
      }
      setSent(minutes);
    });
  }

  if (!catalogue.open.accounts) {
    return (
      <section className="narrow">
        <h1>{title}</h1>
        <p>
          The accounts are not open yet. The free solution can be downloaded without an account,
          from the <a href="#/">catalogue</a>.
        </p>
      </section>
    );
  }
  if (sent) {
    return (
      <section className="narrow" role="status">
        <h1>Check your email</h1>
        <p>
          A link to sign in is on its way to <strong>{email}</strong>. It works once, for {sent}{" "}
          minutes.
        </p>
        <p>
          Nothing after a few minutes? Look in the spam, then{" "}
          <button type="button" className="link" onClick={() => setSent(0)}>
            ask for another link
          </button>
          .
        </p>
      </section>
    );
  }
  return (
    <section className="narrow">
      <h1>{title}</h1>
      <p>
        Write your address: you will receive a link to sign in. There is no password. Your account
        is created the first time you sign in.
      </p>
      <form onSubmit={submit}>
        <label>
          Email address
          <input
            type="email"
            autoComplete="email"
            required
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <button disabled={busy}>Send me a link</button>
      </form>
      {failure}
    </section>
  );
}

/** The page of the link of an email. A button: the programs that check the links press none. */
export function OpenLink({
  api,
  secret,
  onSignedIn,
}: {
  api: Api;
  secret: string;
  onSignedIn: () => void;
}) {
  const { busy, run, failure } = useAction();
  const open = () =>
    run(async () => {
      await api.post("/session", { secret });
      onSignedIn();
      go(afterSignIn());
    });
  return (
    <section className="narrow">
      <h1>Open your account</h1>
      <p>This link works only once.</p>
      <button type="button" disabled={busy} onClick={open}>
        Sign in
      </button>
      {failure && (
        <>
          {failure}
          <p>
            <a href="#/sign-in">Ask for a new link</a>
          </p>
        </>
      )}
    </section>
  );
}
