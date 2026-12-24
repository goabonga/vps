// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Client, Thread } from "./client";
import { Loom } from "./Loom";
import { writeRoute } from "./route";
import { NameForm, Problem } from "./ui";
import { useAction } from "./useAction";

/** The picture of the first page: a few of the threads are ours. */
const PICTURE: Thread[] = Array.from({ length: 42 }, (_, index) => {
  const mine: Record<number, string> = { 9: "same", 17: "breaks", 24: "same", 31: "check" };
  if (mine[index]) return ["", mine[index], "used"];
  return ["", index % 5 === 2 ? "changed" : index % 13 === 6 ? "removed" : "", ""];
});

export function Home({ client }: { client: Client }) {
  const { busy, error, run } = useAction();
  return (
    <>
      <h1>Their API changes. What breaks in your code?</h1>
      <p className="lead">
        You use four operations of an API that has a hundred. Say which ones, and which fields. For
        each new version of its description, Accroc only talks about those.
      </p>
      <div className="row">
        <button
          type="button"
          className="main"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              const { key, api } = await client.demo();
              window.location.hash = writeRoute({ link: key, api });
            })
          }
        >
          Open the example
        </button>
        <span role="status">{busy ? "Preparing…" : ""}</span>
      </div>
      {error && <Problem>{error}</Problem>}
      <div aria-hidden="true" className="picture">
        <Loom threads={PICTURE} before="before" after="after" />
      </div>
      <section aria-labelledby="how-title" className="how">
        <h2 id="how-title">In three steps</h2>
        <ol>
          <li>
            <h3>Add the OpenAPI description</h3>
            <p>The one that your code knows. Its examples and its prose are not kept.</p>
          </li>
          <li>
            <h3>Say what you use</h3>
            <p>
              By hand, or from a HAR recording that is read in your browser: no password and no
              customer data leaves it.
            </p>
          </li>
          <li>
            <h3>Add the next one</h3>
            <p>
              You read what breaks, with the before and the after, and what you can ignore. A
              pipeline can do it for you.
            </p>
          </li>
        </ol>
      </section>
      <section aria-labelledby="start-title">
        <h2 id="start-title">Start</h2>
        <NameForm
          label="Name of your team or project"
          hint="No account and no email address. You get a private address, to keep."
          action="Create the space"
          onSubmit={async (name) => {
            const { key } = await client.createSpace(name);
            window.location.hash = writeRoute({ link: key });
          }}
        />
      </section>
      <section aria-labelledby="not-title">
        <h2 id="not-title">What Accroc does not know</h2>
        <p>
          It reads the description, not the API: a change that the provider did not describe stays
          invisible. It calls no address, watches nothing by itself and does not see your code.
          “Nothing breaks” means: nothing, in what you declared.
        </p>
      </section>
    </>
  );
}
