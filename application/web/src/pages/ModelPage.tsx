// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { ReactNode } from "react";

import type { Account, Api, Model, Offer } from "../api";
import { MACHINES, price, REASONS, TASKS, wake, weight } from "../models";
import { samples } from "../samples";
import { Command, Lamp } from "../ui";
import { Wish } from "./Wish";

const ABILITIES = {
  stream: "answers as it writes",
  tools: "calls functions",
  vision: "reads pictures",
  json: "keeps to a JSON schema",
};

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Facts({ model }: { model: Model }) {
  const { inference: it } = model;
  return (
    <dl className="recap">
      <Fact name="Price">
        {price(model)} (credits)
        {it.start_credits > 0 && `, and ${it.start_credits} for the one who wakes it`}
      </Fact>
      {it.abilities.length > 0 && (
        <Fact name="It also">{it.abilities.map((one) => ABILITIES[one]).join(", ")}</Fact>
      )}
      {it.context && <Fact name="Context">{it.context.toLocaleString("en-GB")} tokens</Fact>}
      {it.voices && <Fact name="Voices">{it.voices.join(", ")}. None can be added</Fact>}
      <Fact name="Machine">
        <code>{it.hardware}</code>
        {it.megabytes > 0 && `, for ${weight(it.megabytes)} of weights`}
      </Fact>
      <Fact name="Tried">
        {it.tried ?? "Not yet. Its engine supports it, and nobody ran it here."}
      </Fact>
      <Fact name="Licence">
        {it.license}
        {it.attribution && `. ${it.attribution}`}
      </Fact>
      <Fact name="Weights">
        {it.repository ? (
          <a href={`https://huggingface.co/${it.repository}/tree/${it.revision ?? "main"}`}>
            {it.repository}
          </a>
        ) : (
          it.origin
        )}
      </Fact>
    </dl>
  );
}

export function ModelPage({
  api,
  offer,
  account,
  id,
}: {
  api: Api;
  offer: Offer;
  /** undefined while nobody knows. */
  account: Account | null | undefined;
  id: string;
}) {
  const model = offer.models.find((one) => one.id === id);
  if (!model) {
    return (
      <section className="narrow">
        <h1>There is no such model here</h1>
        <p>
          <a href="#/">See the catalogue</a>
        </p>
        <Wish api={api} account={account} />
      </section>
    );
  }
  const { inference: it } = model;
  const { machine } = it;
  const base = `${api.url || window.location.origin}/api/v1`;
  return (
    <article className="model">
      <p className="note">
        <a href="#/">Catalogue</a> / {TASKS[it.task]}
      </p>
      <h1>{it.title}</h1>
      <p>
        <code>{model.id}</code>
      </p>
      <p>
        <Lamp machine={machine} />{" "}
        {machine === "asleep" || machine === "stopping"
          ? `The first request wakes it. ${wake(model)}`
          : machine === "on request"
            ? "No machine runs it yet. Ask for it: the seller opens what is wanted."
            : it.waits_for
              ? REASONS[it.waits_for]
              : null}
      </p>
      <div className="split">
        <section aria-label="Its state">
          {it.machine === "on request" ? (
            <Wish api={api} account={account} wanted={it.repository ?? ""} />
          ) : it.machine === "unavailable" ? (
            <p>{MACHINES[it.machine]} for now.</p>
          ) : (
            <p>
              <a href="#/subscribe">See the plans</a>
            </p>
          )}
        </section>
        <Facts model={model} />
      </div>
      <section aria-labelledby="code">
        <h2 id="code">Use it</h2>
        {samples(model, base).map(({ label, text }) => (
          <Command key={label} label={label} text={text} />
        ))}
      </section>
    </article>
  );
}
