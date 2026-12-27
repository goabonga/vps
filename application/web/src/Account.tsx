// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { fetchPerson, type Person, signOut } from "./api";

/** Leads to the accounts: no password is ever typed in this page. */
export function Account({ signUp }: { signUp: boolean }) {
  // undefined while nothing has answered, null when nobody signed in.
  const [person, setPerson] = useState<Person | null>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetchPerson(controller.signal)
      .then(setPerson)
      .catch(() => {
        if (!controller.signal.aborted) {
          setFailed(true);
        }
      });
    return () => controller.abort();
  }, []);

  const leave = () => {
    signOut()
      .then((next) => window.location.assign(next))
      .catch(() => setFailed(true));
  };

  if (failed) {
    return <p role="alert">The sign-in does not answer now. Try again in a few minutes.</p>;
  }
  if (person === undefined) {
    return null;
  }
  if (person === null) {
    return (
      <nav aria-label="Account">
        <a href="/sign-in">Sign in</a>
        {signUp && <a href="/sign-up">Create an account</a>}
      </nav>
    );
  }
  return (
    <section aria-label="Account">
      <p>
        You are signed in as <span data-testid="person">{person.id}</span>.
      </p>
      <button type="button" onClick={leave}>
        Sign out
      </button>
    </section>
  );
}
