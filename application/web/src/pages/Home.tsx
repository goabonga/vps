// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useMemo, useState } from "react";

import type { Account, Api, Model, Offer } from "../api";
import { credits, money, saving } from "../format";
import { type Filters, filtered, isOpen, NO_FILTER, price, SIZES, TASKS, weight } from "../models";
import { Lamp } from "../ui";
import { Wish } from "./Wish";

export function Prices({ offer }: { offer: Offer }) {
  if (!offer.plans.length) {
    return <p>No plan is on sale for now.</p>;
  }
  return (
    <>
      <ul className="plans">
        {offer.plans.map((plan) => (
          <li key={plan.name}>
            <h3>{plan.title}</h3>
            <p className="price">
              {money(plan.month, offer.currency)} <small>per month</small>
            </p>
            <p>
              or {money(plan.year, offer.currency)} per year, {money(saving(plan), offer.currency)}{" "}
              less than twelve months
            </p>
            <p>
              <strong>{credits(plan.credits)} credits</strong> each month for every open model, up
              to {plan.per_minute} requests a minute
            </p>
            {offer.open.payment && (
              <a className="button" href={`#/subscribe/${plan.name}`}>
                Choose {plan.title}
              </a>
            )}
          </li>
        ))}
      </ul>
      <p className="note">
        {offer.note} The price of a request follows the machine that its model needs. When the
        credits of the month are used up, the requests are refused until the next month: you never
        pay more than your plan. The credits that are left do not move to the next month.
      </p>
    </>
  );
}

function Choice({
  label,
  all,
  value,
  options,
  onChange,
}: {
  label: string;
  all: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{all}</option>
        {options.map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function Catalogue({ models }: { models: Model[] }) {
  const [wanted, setWanted] = useState<Filters>(NO_FILTER);
  // What can be called now comes first.
  const shown = useMemo(
    () => filtered(models, wanted).sort((one, two) => Number(isOpen(two)) - Number(isOpen(one))),
    [models, wanted],
  );
  const change = (values: Partial<Filters>) => setWanted({ ...wanted, ...values });
  const licenses = [...new Set(models.map((one) => one.inference.license))].sort();
  return (
    <>
      <form className="filters" role="search" onSubmit={(event) => event.preventDefault()}>
        <label>
          Search
          <input
            type="search"
            placeholder="qwen, vision, translation…"
            value={wanted.text}
            onChange={(event) => change({ text: event.target.value })}
          />
        </label>
        <Choice
          label="Task"
          all="Every task"
          value={wanted.task}
          options={Object.entries(TASKS)}
          onChange={(task) => change({ task })}
        />
        <Choice
          label="Size"
          all="Every size"
          value={wanted.size}
          options={Object.entries(SIZES).map(([key, [text]]) => [key, text])}
          onChange={(size) => change({ size })}
        />
        <Choice
          label="Licence"
          all="Every licence"
          value={wanted.license}
          options={licenses.map((one) => [one, one])}
          onChange={(license) => change({ license })}
        />
        <Choice
          label="State"
          all="Every state"
          value={wanted.state}
          options={[
            ["open", "Open now"],
            ["ready", "Ready, without a wait"],
            ["on request", "On request"],
            ["unavailable", "Unavailable"],
            ["tried", "Really tried here"],
          ]}
          onChange={(state) => change({ state })}
        />
      </form>
      <p role="status" className="note">
        {shown.length} of {models.length} models
      </p>
      <ul className="board">
        {shown.map((model) => (
          <li key={model.id}>
            <h3>
              <a href={`#/models/${model.id}`}>{model.inference.title}</a>
              <code>{model.id}</code>
            </h3>
            <span>
              {TASKS[model.inference.task]}
              {model.inference.abilities.includes("vision") && ", sees pictures"}
            </span>
            <span>
              {model.inference.megabytes > 0 && `${weight(model.inference.megabytes)}, `}
              {model.inference.license}
            </span>
            <span className="cost">{price(model)}</span>
            <Lamp machine={model.inference.machine} />
          </li>
        ))}
      </ul>
      {!shown.length && (
        <p>
          No model matches.{" "}
          <button type="button" className="link" onClick={() => setWanted(NO_FILTER)}>
            Show all of them
          </button>
        </p>
      )}
    </>
  );
}

export function Home({
  api,
  offer,
  account,
}: {
  api: Api;
  offer: Offer;
  account: Account | null | undefined;
}) {
  const open = offer.models.filter(isOpen).length;
  const tried = offer.models.filter((one) => one.inference.tried).length;
  return (
    <>
      <section className="hero">
        <h1>Open models, one key</h1>
        <p className="lead">
          Text, code, embeddings, voices and pictures, through the API that your programs already
          speak. The machines sleep until you call them.
        </p>
        <p className="actions">
          <a className="button" href="#/docs">
            Use the API
          </a>
          <a href="#/subscribe">See the plans</a>
        </p>
      </section>

      <section aria-labelledby="catalogue">
        <h2 id="catalogue">The models</h2>
        <p>
          {open} open now, {tried} really run by us. The page of each model says which, on what, and
          in how long.
        </p>
        <Catalogue models={offer.models} />
      </section>

      <section aria-labelledby="prices">
        <h2 id="prices">Prices</h2>
        <Prices offer={offer} />
      </section>

      <section aria-labelledby="limits" className="split">
        <div>
          <h2 id="limits">What to know first</h2>
          <ul>
            <li>
              The first request to a machine that sleeps wakes it: a minute, or many for a large
              model. The next ones only take the time of the work.
            </li>
            <li>
              Whoever wakes a machine with a graphics card pays for its start, once. The small
              models have no such price.
            </li>
            <li>A model fits in one machine, of 80 GB at most: the largest ones are not here.</li>
            <li>No speed and no availability is promised. A request that fails is not charged.</li>
            <li>
              No picture of a person, no copied voice and no sexual content:{" "}
              <a href="#/uses">the rules</a>.
            </li>
          </ul>
        </div>
        <div>
          <Wish api={api} account={account} />
        </div>
      </section>
    </>
  );
}
