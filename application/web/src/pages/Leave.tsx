// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Account, Api, Catalogue } from "../api";
import { day, perPeriod } from "../format";
import { useAction } from "../action";
import { Contact } from "./Legal";
import { SignIn } from "./SignIn";

type Props = {
  api: Api;
  catalogue: Catalogue;
  account: Account | null;
  refresh: () => Promise<void>;
};

function Recap({ account, catalogue }: { account: Account; catalogue: Catalogue }) {
  const { subscription } = account;
  return (
    <dl className="recap">
      <div>
        <dt>Account</dt>
        <dd>{account.email}</dd>
      </div>
      <div>
        <dt>Contract</dt>
        <dd>
          Chevêtre subscription,{" "}
          {subscription.period && perPeriod(catalogue.offer, subscription.period)}, ordered on{" "}
          {subscription.started_at && day(subscription.started_at)}
        </dd>
      </div>
      <div>
        <dt>Order</dt>
        <dd>
          <code className="long">{subscription.order}</code>
        </dd>
      </div>
    </dl>
  );
}

function SignedOut({
  api,
  catalogue,
  title,
  after,
}: Omit<Props, "account" | "refresh"> & { title: string; after: string }) {
  return (
    <>
      <SignIn api={api} catalogue={catalogue} title={title} after={after} />
      <Contact />
    </>
  );
}

/** The cancellation online, without a detour: who, which contract, and one button. */
export function Cancel({ api, catalogue, account, refresh }: Props) {
  const [done, setDone] = useState<{ ends_at: string | null }>();
  const { busy, run, failure } = useAction();
  if (!account) {
    return (
      <SignedOut api={api} catalogue={catalogue} title="Cancel your contract" after="/cancel" />
    );
  }
  const { state } = account.subscription;
  const notify = () =>
    run(async () => {
      setDone(await api.post<{ ends_at: string | null }>("/cancellation"));
      await refresh();
    });
  if (done) {
    return (
      <section className="narrow" role="status">
        <h1>Your contract is cancelled</h1>
        <p>
          It ends on {done.ends_at ? day(done.ends_at) : "the last day of the period that is paid"}.
          The confirmation is on its way to {account.email}. Nothing more will be charged.
        </p>
        <p>Until then, everything stays open. After that, your files stay yours.</p>
      </section>
    );
  }
  return (
    <section className="narrow">
      <h1>Cancel your contract</h1>
      {["active", "unpaid", "blocked"].includes(state) ? (
        <>
          <Recap account={account} catalogue={catalogue} />
          <p>
            The cancellation takes effect at the end of the period that is paid
            {account.subscription.state === "active" &&
              account.subscription.until &&
              `, on ${day(account.subscription.until)}`}
            .
          </p>
          <button type="button" disabled={busy} onClick={notify}>
            Notify the cancellation
          </button>
          {account.subscription.may_withdraw && (
            <p>
              You can also <a href="#/withdraw">withdraw from the contract</a> and be refunded.
            </p>
          )}
        </>
      ) : state === "ending" && account.subscription.until ? (
        <p>Your contract is already cancelled. It ends on {day(account.subscription.until)}.</p>
      ) : (
        <p>There is no running contract on the account {account.email}.</p>
      )}
      {failure}
    </section>
  );
}

/** The withdrawal online: what the law asks to offer for the whole time that it lasts. */
export function Withdraw({ api, catalogue, account, refresh }: Props) {
  const [done, setDone] = useState(false);
  const { busy, run, failure } = useAction();
  if (!account) {
    return (
      <SignedOut
        api={api}
        catalogue={catalogue}
        title="Withdraw from the contract"
        after="/withdraw"
      />
    );
  }
  const confirm = () =>
    run(async () => {
      await api.post("/withdrawal");
      setDone(true);
      await refresh();
    });
  if (done) {
    return (
      <section className="narrow" role="status">
        <h1>Your withdrawal is recorded</h1>
        <p>
          The contract has ended. The acknowledgement is on its way to {account.email}, and the
          refund goes to the means of payment that you used, within 14 days.
        </p>
      </section>
    );
  }
  return (
    <section className="narrow">
      <h1>Withdraw from the contract</h1>
      {account.subscription.may_withdraw ? (
        <>
          <Recap account={account} catalogue={catalogue} />
          <p>
            You withdraw from this contract: your subscription stops today, and you are refunded.
            You do not have to say why.
          </p>
          <button type="button" disabled={busy} onClick={confirm}>
            Confirm withdrawal
          </button>
        </>
      ) : account.subscription.state === "none" ? (
        <p>There is no contract on the account {account.email}.</p>
      ) : (
        <p>
          It is too late to withdraw: the 14 days have passed, or you asked for the delivery of a
          paid solution. You can still <a href="#/cancel">cancel your contract</a>.
        </p>
      )}
      {failure}
    </section>
  );
}
