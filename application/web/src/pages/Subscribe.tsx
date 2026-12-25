// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Account, Api, Offer, Period } from "../api";
import { credits, money, perPeriod, saving } from "../format";
import { useAction } from "../action";
import { SignIn } from "./SignIn";

/** The last page before the one of Stripe: what is bought, for how much, and what it commits to. */
export function Subscribe({
  api,
  offer,
  account,
  wanted,
  leave = (url) => window.location.assign(url),
}: {
  api: Api;
  offer: Offer;
  account: Account | null;
  wanted?: string;
  leave?: (url: string) => void;
}) {
  const [name, setName] = useState(wanted ?? offer.plans[0]?.name);
  const plan = offer.plans.find((one) => one.name === name) ?? offer.plans[0];
  const [period, setPeriod] = useState<Period>("month");
  const [business, setBusiness] = useState<boolean>();
  const [accepted, setAccepted] = useState(false);
  const { busy, run, failure } = useAction();

  if (!offer.open.payment || !plan) {
    return (
      <section className="narrow">
        <h1>Subscribe</h1>
        <p>
          The payment is not open: nobody can subscribe for now, and nothing will be asked of you.
        </p>
      </section>
    );
  }
  if (!account) {
    return (
      <SignIn
        api={api}
        offer={offer}
        after={`/subscribe/${plan.name}`}
        title="Subscribe: first, your account"
      />
    );
  }
  if (account.subscription.opens || account.subscription.state === "unpaid") {
    return (
      <section className="narrow">
        <h1>Subscribe</h1>
        <p>
          You already have a subscription. To change your plan, open{" "}
          <a href="#/account">your account</a>.
        </p>
      </section>
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const { url } = await api.post<{ url: string }>("/chevetre/checkout", {
        plan: plan.name,
        period,
        amount: plan[period],
        terms_version: offer.terms_version,
        accepts_terms: accepted,
        as_business: business,
      });
      leave(url);
    });
  }

  return (
    <section className="narrow">
      <h1>Subscribe</h1>
      <form onSubmit={submit}>
        <fieldset>
          <legend>Plan</legend>
          {offer.plans.map((one) => (
            <label key={one.name} className="choice">
              <input
                type="radio"
                name="plan"
                checked={plan.name === one.name}
                onChange={() => setName(one.name)}
              />
              <span>
                <strong>{one.title}</strong>, {credits(one.credits)} credits a month
              </span>
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>Period</legend>
          {(["month", "year"] as const).map((value) => (
            <label key={value} className="choice">
              <input
                type="radio"
                name="period"
                checked={period === value}
                onChange={() => setPeriod(value)}
              />
              <span>
                <strong>{perPeriod(offer, plan, value)}</strong>
                {value === "year" &&
                  `, ${money(saving(plan), offer.currency)} less than twelve months`}
              </span>
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>You are buying</legend>
          <label className="choice">
            <input
              type="radio"
              name="as"
              required
              checked={business === false}
              onChange={() => setBusiness(false)}
            />
            <span>for yourself, as a consumer</span>
          </label>
          <label className="choice">
            <input
              type="radio"
              name="as"
              checked={business === true}
              onChange={() => setBusiness(true)}
            />
            <span>for your business</span>
          </label>
        </fieldset>

        <h2>Your order</h2>
        <dl className="recap">
          <div>
            <dt>What</dt>
            <dd>
              {credits(plan.credits)} credits each month, for the operations and the models of the{" "}
              <a href="#/">home page</a>, from the page or by the API. The machines sleep when they
              are idle: the first request can wait a minute or more.
            </dd>
          </div>
          <div>
            <dt>Price</dt>
            <dd>
              {perPeriod(offer, plan, period)}. {offer.note}
            </dd>
          </div>
          <div>
            <dt>Limit</dt>
            <dd>Beyond the credits, the requests are refused. Nothing more is ever charged.</dd>
          </div>
          <div>
            <dt>Renewal</dt>
            <dd>Automatic, every {period}, until you cancel.</dd>
          </div>
          <div>
            <dt>Cancellation</dt>
            <dd>Online, at any time. It takes effect at the end of the period that is paid.</dd>
          </div>
          <div>
            <dt>Withdrawal</dt>
            <dd>
              14 days, with a refund, as long as you have not asked for the service to start. We
              will ask you before the first request.
            </dd>
          </div>
          <div>
            <dt>Payment</dt>
            <dd>On the page of Stripe. Your card never goes through our site.</dd>
          </div>
        </dl>
        <label className="choice">
          <input
            type="checkbox"
            required
            checked={accepted}
            onChange={(event) => setAccepted(event.target.checked)}
          />
          <span>
            I have read and accept the{" "}
            <a href="#/terms" target="_blank">
              terms of sale
            </a>{" "}
            (version {offer.terms_version})
          </span>
        </label>
        <button disabled={busy}>Order with obligation to pay</button>
      </form>
      {failure}
    </section>
  );
}
