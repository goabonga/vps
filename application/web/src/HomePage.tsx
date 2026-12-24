// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { caller } from "./client";
import { keyIn, link } from "./route";
import { Problem } from "./ui";
import { useAction } from "./useAction";

export function HomePage({ apiUrl }: { apiUrl: string }) {
  const { busy, error, run } = useAction();
  const [name, setName] = useState("");
  const [lost, setLost] = useState("");

  function open(path: string, body?: unknown) {
    return run(async () => {
      const { key } = await caller(apiUrl)<{ key: string }>("POST", path, body);
      location.hash = link(key, "today");
    });
  }

  return (
    <main className="home">
      <p className="stencil">Remise</p>
      <h1>
        “80 chairs and 2 tents, <em>from Friday to Monday</em>?”
      </h1>
      <p className="lead">
        Remise replaces the notebook of the equipment that an association or a small town hall
        lends. You see what is really free on these days, without what is late, broken or still
        drying. And the same chair is never promised twice.
      </p>
      <button className="main" disabled={busy} onClick={() => void open("/sheds/example")}>
        Open the example
      </button>
      <p className="hint">An invented shed, with a late loan and a broken speaker. No account.</p>
      {error && <Problem>{error}</Problem>}

      <ol className="steps">
        <li>
          <h2>Promise</h2>
          <p>Two dates, some quantities. You see what is left, and the name of who has the rest.</p>
        </li>
        <li>
          <h2>Count at the door</h2>
          <p>With one hand, at the departure and at the return: good, to clean, broken, missing.</p>
        </li>
        <li>
          <h2>Get it signed</h2>
          <p>The borrower scans the QR code on the crate, reads the count and signs.</p>
        </li>
      </ol>

      <form
        className="panel"
        onSubmit={(event) => {
          event.preventDefault();
          void open("/sheds", { name });
        }}
      >
        <h2>Open your shed</h2>
        <label>
          Its name
          <input
            required
            maxLength={80}
            value={name}
            placeholder="Festival committee, town hall shed…"
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <button className="second" disabled={busy}>
          Create
        </button>
        <p className="hint">
          You get a private link. It is the only key: keep it, it cannot be found again.
        </p>
      </form>

      <form
        className="panel"
        onSubmit={(event) => {
          event.preventDefault();
          location.hash = link(keyIn(lost), "today");
        }}
      >
        <h2>Do you already have a link?</h2>
        <label>
          Paste it here
          <input
            value={lost}
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => setLost(event.target.value)}
          />
        </label>
        <button className="second" disabled={!keyIn(lost)}>
          Open
        </button>
      </form>

      <section className="limits">
        <h2>What Remise does not do</h2>
        <p>
          No payment, no deposit, no invoice. The signature notes who accepted which count, and
          when; it does not check who the person is. The contact of a borrower is erased 30 days
          after the return, when the shed is opened. A shed that nobody opens is erased after a
          year.
        </p>
      </section>
    </main>
  );
}
