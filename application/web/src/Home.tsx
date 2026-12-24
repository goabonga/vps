// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { type Client, type Part, PARTS } from "./client";
import { link, secretIn } from "./route";
import { Field, Problem } from "./ui";
import { useAction } from "./useData";
import { PART, STATE, type State } from "./words";

/** The drawing of the first page. */
const SAMPLE: Partial<Record<Part, State>> = {
  roof: "guarantee",
  pipes: "guarantee",
  lift: "contract",
  building: "contract",
};

export function Home({ client, opened }: { client: Client; opened: (secret: string) => void }) {
  const [name, setName] = useState("");
  const [pasted, setPasted] = useState("");
  const { busy, error, run } = useAction();

  const open = async (creation: Promise<string>, keep: boolean) => {
    const secret = await creation;
    if (keep) {
      opened(secret);
    }
    window.location.hash = link(secret);
  };
  const create = (event: FormEvent) => {
    event.preventDefault();
    run(() => open(client.create(name), true));
  };

  return (
    <div className="home">
      <section className="pitch">
        <div className="house" aria-hidden="true">
          {PARTS.map((part) => (
            <div key={part} className={`room ${part} ${SAMPLE[part] ?? "empty"}`}>
              <span className="name">{PART[part]}</span>
              {SAMPLE[part] && <span className="state">{STATE[SAMPLE[part]]}</span>}
            </div>
          ))}
        </div>
        <p className="plate" aria-hidden="true">
          14
        </p>
        <h1>Before you pay for the repair, see whether somebody else owes it.</h1>
        <p className="lead">
          Main courante keeps the log of a small co-owned building in France, managed by one of its
          owners, a volunteer (<i lang="fr">syndic bénévole</i>): the works and their guarantees,
          the contracts, the checks. It tells what falls due, shares each expense to the exact cent,
          and fits in one file on the day you hand it over.
        </p>
        <p className="actions">
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => run(() => open(client.example(), false))}
          >
            Open the example
          </button>
          <span className="hint">An invented building, for you alone, deleted after a week.</span>
        </p>
        <Problem code={error} />
      </section>

      <section className="ways" aria-label="Start">
        <form onSubmit={create}>
          <h2>Open the log of a building</h2>
          <Field label="Its name or its address">
            {(props) => (
              <input
                {...props}
                required
                maxLength={80}
                value={name}
                placeholder="12 rue Haute"
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </Field>
          <button type="submit" disabled={busy}>
            Create
          </button>
        </form>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            window.location.hash = link(secretIn(pasted));
          }}
        >
          <h2>Come back with a link</h2>
          <Field label="The link of the building">
            {(props) => (
              <input
                {...props}
                value={pasted}
                autoComplete="off"
                onChange={(event) => setPasted(event.target.value)}
              />
            )}
          </Field>
          <button type="submit" disabled={!secretIn(pasted)}>
            Open
          </button>
        </form>
      </section>

      <section className="limits">
        <h2>What this log does not do</h2>
        <p>
          It does not keep the accounts, calls for no funds, keeps no document and gives no legal
          advice. It counts days and cents; the co-ownership rules and the laws decide.
        </p>
        <p>
          There is no account: the link of the building is the only key. Do not write names of
          people, the lots are enough. A building that nobody opens for three years is deleted.
        </p>
      </section>
    </div>
  );
}
