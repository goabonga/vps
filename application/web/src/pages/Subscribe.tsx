// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Account, Api, Catalogue, Period } from "../api";
import { amountOf, money, perPeriod, saving } from "../format";
import { useAction } from "../action";
import { SignIn } from "./SignIn";

/** The last page before the one of Stripe: what is bought, for how much, and what it commits to. */
export function Subscribe({
  api,
  catalogue,
  account,
  wanted,
  leave = (url) => window.location.assign(url),
}: {
  api: Api;
  catalogue: Catalogue;
  account: Account | null;
  wanted?: string;
  leave?: (url: string) => void;
}) {
  const { offer, open, solutions } = catalogue;
  const [period, setPeriod] = useState<Period>(wanted === "month" ? "month" : "year");
  const [business, setBusiness] = useState<boolean>();
  const [accepted, setAccepted] = useState(false);
  const { busy, run, failure } = useAction();

  if (!open.payment) {
    return (
      <section className="narrow">
        <h1>Subscribe</h1>
        <p>
          The payment is not open: nobody can subscribe for now, and nothing will be asked of you.
          The free solution can be downloaded from the <a href="#/">catalogue</a>.
        </p>
      </section>
    );
  }
  if (!account) {
    return (
      <SignIn
        api={api}
        catalogue={catalogue}
        after={`/subscribe/${period}`}
        title="Subscribe: first, your account"
      />
    );
  }
  if (account.subscription.opens || account.subscription.state === "unpaid") {
    return (
      <section className="narrow">
        <h1>Subscribe</h1>
        <p>
          You already have a subscription. To change from the month to the year, open{" "}
          <a href="#/account">your account</a>.
        </p>
      </section>
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const { url } = await api.post<{ url: string }>("/checkout", {
        period,
        amount: amountOf(offer, period),
        terms_version: offer.terms_version,
        accepts_terms: accepted,
        as_business: business,
      });
      leave(url);
    });
  }

  const paid = solutions.filter((solution) => !solution.free).length;

  return (
    <section className="narrow">
      <h1>Subscribe</h1>
      <form onSubmit={submit}>
        <fieldset>
          <legend>Period</legend>
          {(["year", "month"] as const).map((value) => (
            <label key={value} className="choice">
              <input
                type="radio"
                name="period"
                checked={period === value}
                onChange={() => setPeriod(value)}
              />
              <span>
                <strong>{perPeriod(offer, value)}</strong>
                {value === "year" &&
                  `, ${money(saving(offer), offer.currency)} less than twelve months`}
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
              Access to the solutions of the catalogue ({paid} by subscription today), to their new
              versions and to their documentation, by download. The <a href="#/">catalogue</a> lists
              what is there now.
            </dd>
          </div>
          <div>
            <dt>Price</dt>
            <dd>
              {perPeriod(offer, period)}. {offer.note}
            </dd>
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
              14 days, with a refund, as long as you have not asked for the delivery of a paid
              solution. We will remind you before the first one.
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
